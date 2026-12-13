import pytest


def test_preview_is_bound_to_the_requested_site_and_rejects_sensitive_links():
    from app.domain.publication import PageAddress, Preview, RejectedAddress

    address = PageAddress.parse("https://Docs.Example.org/guide#chapter")
    card = Preview.create(address, "  Глава  1  ", "строка   текста")
    assert card.site == "docs.example.org"
    assert card.title == "Глава 1"
    assert card.description == "строка текста"
    assert address.value == "https://docs.example.org/guide"
    for url in (
        "https://localhost/",
        "https://user:password@example.org/",
        "https://example.org/?token=private",
        "https://[::1]/",
        "http://example.org/",
        "javascript:alert(1)",
    ):
        with pytest.raises(RejectedAddress):
            PageAddress.parse(url)
