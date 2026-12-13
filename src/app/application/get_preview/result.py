from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PreviewResult:
    site: str
    title: str
    description: str
    cover: bytes | None
    publisher: str | None = None
    player: str | None = None
    embedded: bool | None = None
