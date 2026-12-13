import asyncio
from io import BytesIO
from unittest.mock import AsyncMock, Mock, patch

import pytest
from PIL import Image

from app.application.get_preview.handler import GetPreviewHandler
from app.application.get_preview.query import GetPreviewQuery
from app.application.ports import SourceUnavailable
from app.domain.publication import PageAddress, RejectedAddress
from app.infrastructure.covers import WebpCover
from app.infrastructure.https import HttpsPages
from app.infrastructure.metadata import OpenGraph


@pytest.mark.asyncio
async def test_https_pins_resolution_and_rejects_redirects() -> None:
    pages = HttpsPages()
    page = PageAddress.parse("https://example.org/a")
    reader = asyncio.StreamReader()
    reader.feed_data(b"HTTP/1.1 302 Moved\r\nLocation: https://localhost/\r\n\r\n")
    reader.feed_eof()
    writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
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
        with pytest.raises(SourceUnavailable):
            await pages.publication(page)
        connect.assert_awaited_once()
        assert connect.await_args.args[:2] == ("1.1.1.1", 443)
        assert connect.await_args.kwargs["server_hostname"] == "example.org"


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
