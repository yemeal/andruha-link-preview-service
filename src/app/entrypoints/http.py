import asyncio
import base64
import secrets
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field

from app.application.get_preview.port import GetPreview, PreviewRejected
from app.application.get_preview.query import GetPreviewQuery
from app.application.ports import SourceUnavailable


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1)


class PreviewResponse(BaseModel):
    site: str
    title: str
    description: str
    cover: str | None
    publisher: str | None = None
    player: str | None = None
    embedded: bool | None = None


def http_app(
    handler: GetPreview, token: str, concurrency: int, timeout: float
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    capacity = asyncio.Semaphore(concurrency)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(*_args: object) -> Response:
        return Response(status_code=422)

    @app.get("/health/live")
    @app.get("/health/ready")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/internal/v1/previews", response_model_exclude_unset=True)
    async def preview(
        body: PreviewRequest,
        response: Response,
        x_service_token: Annotated[str | None, Header()] = None,
    ) -> PreviewResponse:
        if not x_service_token or not secrets.compare_digest(
            x_service_token.encode(), token.encode()
        ):
            raise HTTPException(401)
        if capacity.locked():
            raise HTTPException(429)
        response.headers["Cache-Control"] = "no-store"
        try:
            async with capacity, asyncio.timeout(timeout):
                card = await handler(GetPreviewQuery(body.url))
        except PreviewRejected as error:
            raise HTTPException(422) from error
        except (SourceUnavailable, TimeoutError) as error:
            raise HTTPException(503) from error
        result = PreviewResponse(
            site=card.site,
            title=card.title,
            description=card.description,
            cover=base64.b64encode(card.cover).decode("ascii") if card.cover else None,
        )
        if card.publisher:
            result.publisher = card.publisher
        if card.player:
            result.player = card.player
            result.embedded = card.embedded
        return result

    return app
