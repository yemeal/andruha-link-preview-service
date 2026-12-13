"""Входная граница сценария построения карточки."""

from typing import Protocol

from app.application.get_preview.query import GetPreviewQuery
from app.application.get_preview.result import PreviewResult


class PreviewRejected(Exception):
    """Публикация не соответствует правилам предпросмотра."""


class GetPreview(Protocol):
    async def __call__(self, query: GetPreviewQuery) -> PreviewResult: ...
