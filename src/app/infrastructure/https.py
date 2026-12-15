"""Ограниченный HTTP/1.1 клиент для публичных страниц."""

import asyncio
import socket
import ssl
from contextlib import suppress

import h11

from app.application.ports import ImageContent, SourceUnavailable
from app.domain.public_endpoint import PublicEndpoint
from app.domain.publication import PageAddress, RejectedAddress

HTML = frozenset({b"text/html", b"application/xhtml+xml"})
IMAGES = frozenset({b"image/jpeg", b"image/png", b"image/webp", b"image/gif"})
HTML_LIMIT = 2 * 1024 * 1024
IMAGE_LIMIT = 2 * 1024 * 1024


class HttpsPages:
    def __init__(self) -> None:
        self._tls = ssl.create_default_context()

    async def publication(self, source: PageAddress) -> bytes | ImageContent:
        return await self._read(source, HTML | IMAGES)

    async def image(self, source: PageAddress) -> bytes:
        content = await self._read(source, IMAGES)
        if not isinstance(content, ImageContent):
            raise SourceUnavailable()
        return content.data

    async def _read(
        self,
        source: PageAddress,
        allowed: frozenset[bytes],
    ) -> bytes | ImageContent:
        try:
            async with asyncio.timeout(2.4):
                records = await asyncio.get_running_loop().getaddrinfo(
                    source.host + ".", 443, type=socket.SOCK_STREAM
                )
                target = PublicEndpoint.select(
                    [str(record[4][0]) for record in records]
                )
                reader, writer = await asyncio.open_connection(
                    target.address,
                    443,
                    ssl=self._tls,
                    server_hostname=source.host,
                    ssl_shutdown_timeout=0.2,
                )
                try:
                    protocol = h11.Connection(
                        h11.CLIENT, max_incomplete_event_size=16384
                    )
                    request = h11.Request(
                        method=b"GET",
                        target=source.value.removeprefix(
                            "https://" + source.host
                        ).encode("ascii"),
                        headers=[
                            (b"Host", source.host.encode("ascii")),
                            (b"User-Agent", b"AndruhaPreview/1.0"),
                            (b"Accept-Encoding", b"identity"),
                            (b"Connection", b"close"),
                        ],
                    )
                    writer.write(protocol.send(request) or b"")
                    writer.write(protocol.send(h11.EndOfMessage()) or b"")
                    await writer.drain()
                    return await _receive(reader, protocol, allowed)
                finally:
                    writer.close()
                    with suppress(OSError, TimeoutError):
                        await writer.wait_closed()
        except RejectedAddress:
            raise
        except (OSError, ValueError, h11.ProtocolError) as error:
            raise SourceUnavailable() from error


async def _receive(
    reader: asyncio.StreamReader,
    protocol: h11.Connection,
    allowed: frozenset[bytes],
) -> bytes | ImageContent:
    data = bytearray()
    image = False
    received = 0
    limit = HTML_LIMIT
    while True:
        event = protocol.next_event()
        if event is h11.NEED_DATA:
            chunk = await reader.read(16384)
            received += len(chunk)
            if received > limit + 65536:
                raise SourceUnavailable()
            protocol.receive_data(chunk)
        elif isinstance(event, h11.Response):
            headers = dict(event.headers)
            mime = headers.get(b"content-type", b"").split(b";", 1)[0].strip().lower()
            image = mime in IMAGES
            limit = IMAGE_LIMIT if image else HTML_LIMIT
            if (
                event.status_code != 200
                or mime not in allowed
                or headers.get(b"content-encoding", b"identity").lower() != b"identity"
                or (image and int(headers.get(b"content-length", b"0")) > limit)
            ):
                raise SourceUnavailable()
        elif isinstance(event, h11.Data):
            data.extend(event.data)
            if not image and (
                b"</head>" in data[-len(event.data) - 8 :].lower() or len(data) >= limit
            ):
                return bytes(data[:limit])
            if len(data) > limit:
                raise SourceUnavailable()
        elif isinstance(event, h11.EndOfMessage) and data:
            return ImageContent(bytes(data)) if image else bytes(data)
        else:
            raise SourceUnavailable()
