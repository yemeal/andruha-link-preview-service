from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GetPreviewQuery:
    url: str
