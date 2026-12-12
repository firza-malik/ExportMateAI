from models.schemas import MAX_PAGE_CHARS, ScrapedPage


def test_scraped_page_keeps_long_text_but_caps_it():
    page = ScrapedPage(url="https://example.de/", ok=True, markdown="a" * 100_000)
    assert len(page.markdown) == 100_000
    huge = ScrapedPage(url="https://example.de/", ok=True, markdown="a" * (MAX_PAGE_CHARS + 5000))
    assert len(huge.markdown) == MAX_PAGE_CHARS