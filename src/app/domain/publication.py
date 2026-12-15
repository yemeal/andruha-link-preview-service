"""Проверенные адреса и карточки внешних публикаций."""

import re
from dataclasses import dataclass, replace
from typing import Self
from urllib.parse import parse_qsl, quote, urljoin, urlsplit

MAX_ADDRESS = 2048
MAX_TITLE = 160
MAX_DESCRIPTION = 360
MAX_COVER_BYTES = 192 * 1024
SENSITIVE = re.compile(
    r"(?:token|auth|secret|signature|session|password|credential|api.?key|access.?key|^key$|^code$|^sig$|^jwt$)",
    re.I,
)
HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
UNSAFE_TEXT = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


class RejectedAddress(ValueError):
    """Адрес не подходит для серверного предпросмотра."""


class InvalidPreview(ValueError):
    """Не удалось составить пригодную для показа карточку."""


def _canonical(raw: str) -> str:
    if (
        not raw
        or len(raw) > MAX_ADDRESS
        or "\\" in raw
        or UNSAFE_TEXT.search(raw)
        or any(c.isspace() for c in raw)
    ):
        raise RejectedAddress()
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").encode("idna").decode("ascii").lower()
        port = parts.port
    except ValueError as error:
        raise RejectedAddress() from error
    labels = host.split(".")
    if (
        parts.scheme != "https"
        or parts.username is not None
        or port not in (443, None)
        or len(host) > 253
        or len(labels) < 2
        or labels[-1].isdigit()
        or labels[-1]
        in {"localhost", "local", "internal", "lan", "home", "onion", "arpa", "invalid"}
        or not all(HOST_LABEL.fullmatch(label) for label in labels)
    ):
        raise RejectedAddress()
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,=;-._~")
    if parts.query:
        try:
            values = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=24)
        except ValueError as error:
            raise RejectedAddress() from error
        if any(SENSITIVE.search(key) for key, _ in values):
            raise RejectedAddress()
        path += "?" + quote(parts.query, safe="/%:@!$&'()*+,=;-._~?")
    result = f"https://{host}{path}"
    if len(result) > MAX_ADDRESS:
        raise RejectedAddress()
    return result


@dataclass(frozen=True, slots=True)
class PageAddress:
    value: str

    def __post_init__(self) -> None:
        if _canonical(self.value) != self.value:
            raise RejectedAddress()

    @classmethod
    def parse(cls, raw: str) -> Self:
        return cls(_canonical(raw))

    @property
    def host(self) -> str:
        return urlsplit(self.value).netloc

    def same_site(self, other: Self) -> bool:
        return self.host.removeprefix("www.") == other.host.removeprefix("www.")

    def resolve_reference(self, reference: str) -> Self:
        try:
            return self.parse(urljoin(self.value, reference))
        except ValueError as error:
            raise RejectedAddress() from error


def _plain(value: str, limit: int) -> str:
    return " ".join(UNSAFE_TEXT.sub(" ", value).split())[:limit].rstrip()


@dataclass(frozen=True, slots=True)
class VideoSource:
    reference: str
    media_type: str | None
    stream_only: bool = False

    def resolve(self, base: PageAddress, site: PageAddress) -> tuple[PageAddress, bool]:
        target = base.resolve_reference(self.reference)
        if not target.same_site(site):
            raise RejectedAddress()
        mime = (self.media_type or "").partition(";")[0].strip().lower()
        if mime in {"video/mp4", "video/webm", "video/ogg"} or urlsplit(
            target.value
        ).path.lower().endswith((".mp4", ".webm", ".ogv")):
            return target, False
        if self.stream_only or mime not in {"text/html", ""}:
            raise RejectedAddress()
        return target, True


@dataclass(frozen=True, slots=True)
class Preview:
    source: PageAddress
    title: str
    description: str
    cover: bytes | None = None
    publisher: str | None = None
    player: PageAddress | None = None
    embedded: bool | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.source, PageAddress)
            or (
                self.publisher is not None
                and (not self.publisher or self.publisher != _plain(self.publisher, 80))
            )
            or ((self.player is None) != (self.embedded is None))
            or (self.player is not None and not self.player.same_site(self.source))
            or not self.title
            or self.title != _plain(self.title, MAX_TITLE)
            or self.description != _plain(self.description, MAX_DESCRIPTION)
            or (
                self.cover is not None
                and (
                    not isinstance(self.cover, bytes)
                    or not 0 < len(self.cover) <= MAX_COVER_BYTES
                )
            )
        ):
            raise InvalidPreview()

    @property
    def site(self) -> str:
        return self.source.host

    @classmethod
    def create(cls, address: PageAddress, title: str, description: str) -> Self:
        return cls(
            address, _plain(title, MAX_TITLE), _plain(description, MAX_DESCRIPTION)
        )

    def with_cover(self, cover: bytes) -> Self:
        return replace(self, cover=cover)

    def with_media(
        self,
        publisher: str | None,
        sources: tuple[VideoSource, ...],
        base: PageAddress | None = None,
    ) -> Self:
        """Прямое видео имеет приоритет над внешним проигрывателем."""
        card = replace(self, publisher=_plain(publisher or "", 80) or None)
        for source in sources:
            try:
                target, embedded = source.resolve(base or self.source, self.source)
            except RejectedAddress:
                continue
            if not embedded:
                return replace(card, player=target, embedded=False)
            if card.player is None:
                card = replace(card, player=target, embedded=True)
        return card
