from app.application.get_preview.port import PreviewRejected
from app.application.get_preview.query import GetPreviewQuery
from app.application.get_preview.result import PreviewResult
from app.application.ports import (
    CoverEncoder,
    ImageContent,
    MetadataReader,
    PageReader,
    SourceUnavailable,
)
from app.domain.publication import InvalidPreview, PageAddress, Preview, RejectedAddress


class GetPreviewHandler:
    """Составляет карточку, сохраняя текст при недоступности обложки."""

    def __init__(
        self, pages: PageReader, metadata: MetadataReader, covers: CoverEncoder
    ) -> None:
        self._pages = pages
        self._metadata = metadata
        self._covers = covers

    async def __call__(self, query: GetPreviewQuery) -> PreviewResult:
        try:
            source = PageAddress.parse(query.url)
            document = await self._pages.publication(source)
            if isinstance(document, ImageContent):
                card = Preview.create(source, source.host, "").with_cover(
                    await self._covers.encode(document.data)
                )
            else:
                card = await self._from_page(source, document)
        except (RejectedAddress, InvalidPreview) as error:
            raise PreviewRejected() from error
        return PreviewResult(
            card.site,
            card.title,
            card.description,
            card.cover,
            card.publisher,
            card.player.value if card.player else None,
            card.embedded,
        )

    async def _from_page(self, source: PageAddress, document: bytes) -> Preview:
        fields = self._metadata.extract(document)
        card = Preview.create(
            source, fields.title or source.host, fields.description
        ).with_media(fields.publisher, fields.sources)
        if fields.image:
            try:
                image = await self._pages.image(source.resolve_reference(fields.image))
                card = card.with_cover(await self._covers.encode(image))
            except RejectedAddress, SourceUnavailable, InvalidPreview:
                # Сбой необязательного изображения не отменяет готовую карточку.
                pass
        return card
