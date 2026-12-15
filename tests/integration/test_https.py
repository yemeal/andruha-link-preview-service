import asyncio
from io import BytesIO
from unittest.mock import AsyncMock, Mock, patch

import pytest
from PIL import Image

from app.application.get_preview.handler import GetPreviewHandler
from app.application.get_preview.query import GetPreviewQuery
from app.application.ports import Publication, SourceUnavailable
from app.domain.publication import PageAddress, RejectedAddress
from app.infrastructure.covers import WebpCover
from app.infrastructure.https import HttpsPages
from app.infrastructure.metadata import OpenGraph


def _reader(raw: bytes) -> asyncio.StreamReader:
    reader = asyncio.StreamReader()
    reader.feed_data(raw)
    reader.feed_eof()
    return reader


def _response(
    status: bytes, headers: bytes = b"", body: bytes = b""
) -> asyncio.StreamReader:
    return _reader(b"HTTP/1.1 " + status + b"\r\n" + headers + b"\r\n" + body)


def _redirect(location: bytes, status: bytes = b"302 Found") -> asyncio.StreamReader:
    return _response(status, b"Location: " + location + b"\r\n")


def _writer() -> Mock:
    return Mock(drain=AsyncMock(), wait_closed=AsyncMock())


@pytest.mark.asyncio
async def test_https_pins_resolution_and_rejects_redirects_to_private_targets() -> None:
    pages = HttpsPages()
    page = PageAddress.parse("https://example.org/a")
    reader = _redirect(b"https://localhost/")
    writer = _writer()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection", return_value=(reader, writer)) as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("127.0.0.1", 443))]
        with pytest.raises(RejectedAddress):
            await pages.publication(page)
        connect.assert_not_awaited()
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        with pytest.raises(RejectedAddress):
            await pages.publication(page)
        connect.assert_awaited_once()
        assert connect.await_args.args[:2] == ("1.1.1.1", 443)
        assert connect.await_args.kwargs["server_hostname"] == "example.org"


@pytest.mark.asyncio
async def test_https_follows_three_safe_redirects_with_fresh_resolution() -> None:
    readers = [
        _redirect(
            b"https://www.youtube.com/watch?v=1",
            b"301 Moved Permanently",
        ),
        _redirect(b"/next"),
        _redirect(
            b"https://www.youtube.com/final",
            b"307 Temporary Redirect",
        ),
        _response(
            b"200 OK",
            b"Content-Type: text/html\r\n",
            b"<head></head>",
        ),
    ]
    writers = [_writer() for _ in readers]
    pages = HttpsPages()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection") as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        connect.side_effect = list(zip(readers, writers, strict=True))
        result = await pages.publication(
            PageAddress.parse("https://youtube.com/watch?v=1")
        )
    assert result.address.value == "https://www.youtube.com/final"
    assert result.content == b"<head></head>"
    assert [call.args[0] for call in resolve.await_args_list] == [
        "youtube.com.",
        "www.youtube.com.",
        "www.youtube.com.",
        "www.youtube.com.",
    ]
    assert [call.kwargs["server_hostname"] for call in connect.await_args_list] == [
        "youtube.com",
        "www.youtube.com",
        "www.youtube.com",
        "www.youtube.com",
    ]
    assert connect.await_count == 4


@pytest.mark.asyncio
async def test_https_rejects_fourth_redirect() -> None:
    readers = [_redirect(f"/{index}".encode()) for index in range(1, 5)]
    writers = [_writer() for _ in readers]
    pages = HttpsPages()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection") as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        connect.side_effect = list(zip(readers, writers, strict=True))
        with pytest.raises(SourceUnavailable):
            await pages.publication(PageAddress.parse("https://example.org/start"))
    assert connect.await_count == 4


@pytest.mark.asyncio
async def test_https_rejects_redirect_loop() -> None:
    readers = [_redirect(b"/next"), _redirect(b"/start")]
    writers = [_writer() for _ in readers]
    pages = HttpsPages()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection") as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        connect.side_effect = list(zip(readers, writers, strict=True))
        with pytest.raises(SourceUnavailable):
            await pages.publication(PageAddress.parse("https://example.org/start"))
    assert connect.await_count == 2


@pytest.mark.parametrize(
    "location",
    [
        b"http://example.org/secure",
        b"https://example.org:8443/",
        b"https://user:password@example.org/",
        b"https://localhost/",
        b"https://127.0.0.1/",
        b"https://example.org/?token=secret",
        b"https://example.org/\\escape",
        b"https://example.org/a b",
        b"javascript:alert(1)",
        b"https://example.org/" + b"a" * 2100,
    ],
)
@pytest.mark.asyncio
async def test_https_rejects_unsafe_redirect_targets(location: bytes) -> None:
    pages = HttpsPages()
    reader = _redirect(location)
    writer = _writer()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection", return_value=(reader, writer)) as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        with pytest.raises(RejectedAddress):
            await pages.publication(PageAddress.parse("https://example.org/start"))
    connect.assert_awaited_once()


@pytest.mark.parametrize(
    "headers",
    [
        b"",
        b"Location: \r\n",
        b"Location: https://example.org/a\r\nLocation: https://example.org/b\r\n",
    ],
)
@pytest.mark.asyncio
async def test_https_requires_single_nonempty_redirect_location(headers: bytes) -> None:
    pages = HttpsPages()
    reader = _response(b"302 Found", headers)
    writer = _writer()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection", return_value=(reader, writer)) as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        with pytest.raises(SourceUnavailable):
            await pages.publication(PageAddress.parse("https://example.org/start"))
    connect.assert_awaited_once()


@pytest.mark.asyncio
async def test_https_revalidates_dns_for_redirect_targets() -> None:
    pages = HttpsPages()
    reader = _redirect(b"https://internal.example/secret")
    writer = _writer()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection", return_value=(reader, writer)) as connect,
    ):
        resolve.side_effect = [
            [(2, 1, 6, "", ("1.1.1.1", 443))],
            [(2, 1, 6, "", ("127.0.0.1", 443))],
        ]
        with pytest.raises(RejectedAddress):
            await pages.publication(PageAddress.parse("https://example.org/start"))
    assert resolve.await_count == 2
    connect.assert_awaited_once()


@pytest.mark.asyncio
async def test_image_fetch_follows_safe_redirect() -> None:
    buf = BytesIO()
    Image.new("RGB", (32, 32), "green").save(buf, "PNG")
    image = buf.getvalue()
    first = _redirect(b"/photo", b"301 Moved Permanently")
    second = _response(b"200 OK", b"Content-Type: image/png\r\n", image)
    writers = [_writer(), _writer()]
    pages = HttpsPages()
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection") as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        connect.side_effect = list(zip([first, second], writers, strict=True))
        result = await pages.image(PageAddress.parse("https://example.org/i"))
    assert result == image
    assert connect.await_count == 2


@pytest.mark.asyncio
async def test_www_redirect_keeps_site_and_exposes_embedded_player() -> None:
    page = _redirect(
        b"https://www.youtube.com/watch?v=mHeh_Dnrq5I&t=96s",
        b"301 Moved Permanently",
    )
    final = _response(
        b"200 OK",
        b"Content-Type: text/html\r\n",
        b'<html><head><meta property="og:title" content="Video">'
        b'<meta property="og:description" content="Description">'
        b'<meta property="og:video:url" '
        b'content="https://www.youtube.com/embed/mHeh_Dnrq5I">'
        b'<meta property="og:video:type" content="text/html"></head><body></body></html>',
    )
    writer = _writer()
    handler = GetPreviewHandler(HttpsPages(), OpenGraph(), WebpCover())
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo") as resolve,
        patch("asyncio.open_connection", side_effect=[(page, writer), (final, writer)]),
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        card = await handler(
            GetPreviewQuery(
                "https://youtube.com/watch?v=mHeh_Dnrq5I&pp=ugUEEgJydQ%3D%3D"
            )
        )
    assert card.site == "youtube.com"
    assert card.title == "Video"
    assert card.player == "https://www.youtube.com/embed/mHeh_Dnrq5I"
    assert card.embedded is True


@pytest.mark.asyncio
async def test_relative_metadata_uses_final_redirect_address() -> None:
    seen: list[str] = []

    class Pages:
        async def publication(self, source: PageAddress) -> Publication:
            assert source.value == "https://example.org/start"
            return Publication(
                PageAddress.parse("https://example.org/articles/one/"),
                b'<meta property="og:title" content="Article">'
                b'<meta property="og:image" content="cover.png">'
                b'<meta property="og:video:url" content="video.mp4">'
                b'<meta property="og:video:type" content="video/mp4">',
            )

        async def image(self, source: PageAddress) -> bytes:
            seen.append(source.value)
            raise SourceUnavailable()

    handler = GetPreviewHandler(Pages(), OpenGraph(), WebpCover())
    card = await handler(GetPreviewQuery("https://example.org/start"))
    assert seen == ["https://example.org/articles/one/cover.png"]
    assert card.player == "https://example.org/articles/one/video.mp4"
    assert card.embedded is False
    assert card.cover is None


@pytest.mark.asyncio
async def test_large_head_still_yields_cover_and_embedded_video() -> None:
    body = (
        b"<!doctype html><html><head><script>"
        + b"x" * (800 * 1024)
        + b'</script><meta property="og:title" content="Big page">'
        b'<meta property="og:image" content="https://example.org/cover.png">'
        b'<meta property="og:video:url" content="https://example.org/embed/1">'
        b'<meta property="og:video:type" content="text/html">'
        b"</head><body></body></html>"
    )
    page = asyncio.StreamReader()
    page.feed_data(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n" + body)
    page.feed_eof()
    buf = BytesIO()
    Image.new("RGB", (320, 180), "red").save(buf, "PNG")
    image = asyncio.StreamReader()
    image.feed_data(
        b"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n\r\n" + buf.getvalue()
    )
    image.feed_eof()
    writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
    handler = GetPreviewHandler(HttpsPages(), OpenGraph(), WebpCover())
    with (
        patch.object(asyncio.get_running_loop(), "getaddrinfo") as resolve,
        patch(
            "asyncio.open_connection",
            side_effect=[(page, writer), (image, writer)],
        ),
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        card = await handler(GetPreviewQuery("https://example.org/watch?v=1"))
    assert card.title == "Big page"
    assert card.player == "https://example.org/embed/1"
    assert card.embedded is True
    assert card.cover is not None


@pytest.mark.asyncio
async def test_image_link_without_extension_returns_one_resized_cover() -> None:
    buf = BytesIO()
    Image.new("RGB", (850, 1700), "blue").save(buf, "PNG")
    reader = asyncio.StreamReader()
    reader.feed_data(
        b"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n\r\n" + buf.getvalue()
    )
    reader.feed_eof()
    writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
    handler = GetPreviewHandler(HttpsPages(), OpenGraph(), WebpCover())
    with (
        patch.object(asyncio.get_running_loop(), "getaddrinfo") as resolve,
        patch("asyncio.open_connection", return_value=(reader, writer)) as connect,
    ):
        resolve.return_value = [(2, 1, 6, "", ("1.1.1.1", 443))]
        card = await handler(GetPreviewQuery("https://example.org/photo/42"))
    connect.assert_awaited_once()
    assert card.player is None
    assert card.cover is not None
    with Image.open(BytesIO(card.cover)) as cover:
        assert cover.format == "WEBP"
        assert cover.size == (360, 720)
