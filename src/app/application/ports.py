from dataclasses import dataclass
from typing import Protocol

from app.domain.publication import PageAddress, VideoSource


class SourceUnavailable(Exception):
    """Источник не ответил или вернул неподходящие данные."""


@dataclass(frozen=True, slots=True)
class Metadata:
    title: str
    description: str
    image: str | None
    sources: tuple[VideoSource, ...] = ()
    publisher: str | None = None


@dataclass(frozen=True, slots=True)
class ImageContent:
    data: bytes


@dataclass(frozen=True, slots=True)
class Publication:
    address: PageAddress
    content: bytes | ImageContent


class PageReader(Protocol):
    async def publication(self, source: PageAddress) -> Publication: ...

    async def image(self, source: PageAddress) -> bytes: ...


class MetadataReader(Protocol):
    def extract(self, document: bytes) -> Metadata: ...


class CoverEncoder(Protocol):
    async def encode(self, image: bytes) -> bytes: ...
