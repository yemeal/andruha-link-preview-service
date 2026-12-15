import httpx2
import pytest


@pytest.mark.asyncio
async def test_internal_preview_resolves_metadata_without_fetching_private_covers():
    from app.application.ports import Publication
    from app.bootstrap import create_app
    from app.domain.publication import PageAddress, RejectedAddress

    class Pages:
        async def publication(self, source: PageAddress) -> Publication:
            assert source.value == "https://example.org/guide"
            return Publication(
                source,
                b'<title>Fallback</title><meta property="og:title" content="A &amp; B">'
                b'<meta name="description" content="Part 1">'
                b'<meta property="og:image" content="https://127.0.0.1/p.png">',
            )

        async def image(self, source: PageAddress) -> bytes:
            raise RejectedAddress()

    app = create_app(service_token="fixture-token", pages=Pages())
    async with httpx2.AsyncClient(
        base_url="http://preview", transport=httpx2.ASGITransport(app=app)
    ) as client:
        path = "/internal/v1/previews"
        body = {"url": "https://example.org/guide"}
        assert (await client.post(path, json=body)).status_code == 401
        headers = {"X-Service-Token": "fixture-token"}
        result = await client.post(path, headers=headers, json=body)
        assert result.status_code == 200
        assert result.json() == {
            "site": "example.org",
            "title": "A & B",
            "description": "Part 1",
            "cover": None,
        }
        bad = {"url": "https://example.org/?token=private"}
        denied = await client.post(path, headers=headers, json=bad)
        assert denied.status_code == 422
        assert "private" not in denied.text
