import os

from fastapi import FastAPI

from app.application.get_preview.handler import GetPreviewHandler
from app.application.ports import PageReader
from app.entrypoints.http import http_app
from app.infrastructure.covers import WebpCover
from app.infrastructure.https import HttpsPages
from app.infrastructure.metadata import OpenGraph


def create_app(*, service_token: str, pages: PageReader) -> FastAPI:
    """Собирает входной и выходные адаптеры вокруг одного сценария."""
    if not service_token.strip():
        raise ValueError("Missing internal credential")
    return http_app(
        GetPreviewHandler(pages, OpenGraph(), WebpCover()), service_token, 4, 5.0
    )


def build_app() -> FastAPI:
    return create_app(
        service_token=os.environ["LINK_PREVIEW_SERVICE_TOKEN"], pages=HttpsPages()
    )
