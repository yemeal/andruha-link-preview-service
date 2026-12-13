import asyncio
from io import BytesIO

from PIL import Image, ImageOps

from app.application.ports import SourceUnavailable

MAX_PIXELS = 12_000_000
MAX_EDGE = 720


class WebpCover:
    async def encode(self, image: bytes) -> bytes:
        return await asyncio.to_thread(self._encode, image)

    @staticmethod
    def _encode(data: bytes) -> bytes:
        try:
            with Image.open(
                BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF"]
            ) as image:
                if image.width * image.height > MAX_PIXELS:
                    raise SourceUnavailable()
                image.thumbnail((MAX_EDGE, MAX_EDGE))
                frame = ImageOps.exif_transpose(image).convert("RGB")
                frame.info.clear()
                result = BytesIO()
                frame.save(result, "WEBP", quality=76)
                return result.getvalue()
        except (
            OSError,
            ValueError,
            SyntaxError,
            Image.DecompressionBombError,
        ) as error:
            raise SourceUnavailable() from error
