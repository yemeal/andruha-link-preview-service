from html.parser import HTMLParser

from app.application.ports import Metadata, SourceUnavailable
from app.domain.publication import VideoSource


class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.fields: dict[str, str] = {}
        self.title: list[str] = []
        self.in_title = False
        self.finished = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.finished:
            return
        if tag == "body":
            self.finished = True
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            values = dict(attrs)
            key = (values.get("property") or values.get("name") or "").lower()
            value = (values.get("content") or "").strip()
            if (
                key
                in {
                    "og:title",
                    "og:description",
                    "description",
                    "og:image",
                    "og:image:url",
                    "og:image:secure_url",
                    "og:site_name",
                    "twitter:title",
                    "twitter:description",
                    "twitter:image",
                    "twitter:image:src",
                    "og:video",
                    "og:video:url",
                    "og:video:secure_url",
                    "og:video:type",
                    "twitter:player",
                    "twitter:player:stream",
                    "twitter:player:stream:content_type",
                }
                and value
            ):
                self.fields.setdefault(key, value)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if tag == "head":
            self.finished = True

    def handle_data(self, data: str) -> None:
        if self.in_title and not self.finished:
            self.title.append(data)


class OpenGraph:
    def extract(self, document: bytes) -> Metadata:
        head = _Head()
        try:
            head.feed(document.decode("utf-8-sig", errors="replace"))
            head.close()
        except (ValueError, AssertionError) as error:
            raise SourceUnavailable() from error
        fields = head.fields
        sources = [
            VideoSource(fields[key], fields.get("og:video:type"))
            for key in ("og:video:secure_url", "og:video", "og:video:url")
            if key in fields
        ]
        if stream := fields.get("twitter:player:stream"):
            sources.append(
                VideoSource(
                    stream,
                    fields.get("twitter:player:stream:content_type"),
                    stream_only=True,
                )
            )
        if player := fields.get("twitter:player"):
            sources.append(VideoSource(player, "text/html"))
        return Metadata(
            fields.get("og:title")
            or fields.get("twitter:title")
            or "".join(head.title),
            fields.get("og:description")
            or fields.get("twitter:description")
            or fields.get("description", ""),
            fields.get("og:image:secure_url")
            or fields.get("og:image")
            or fields.get("og:image:url")
            or fields.get("twitter:image")
            or fields.get("twitter:image:src"),
            tuple(sources),
            fields.get("og:site_name"),
        )
