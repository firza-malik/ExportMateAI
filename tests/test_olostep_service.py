import socket
import httpx
import pytest

from config import Settings
from services.olostep_service import (
    BudgetExceededError, OlostepAuthError, OlostepError, OlostepService,
)

FAKE_KEY = "test-key-SECRET-123456"


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    """Every hostname resolves to a public IP, so no real DNS is used."""
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))],
    )


def make_service(handler, **overrides) -> OlostepService:
    cfg = Settings(**{"olostep_api_key": FAKE_KEY, "max_search_queries": 2,
                      "max_scrapes_per_run": 2, **overrides})
    client = httpx.Client(base_url="https://api.olostep.com",
                          transport=httpx.MockTransport(handler))
    return OlostepService(config=cfg, client=client, api_key=FAKE_KEY, sleep=lambda s: None)


def test_search_keeps_safe_links_and_drops_unsafe():
    def handler(request):
        assert request.headers["Authorization"] == f"Bearer {FAKE_KEY}"
        return httpx.Response(200, json={
            "credits_consumed": 15,
            "result": {"links": [
                {"url": "https://shop.example.de/about", "title": "Shop", "description": "Textile shop"},
                {"url": "http://localhost/admin", "title": "evil", "description": "x"},
                {"url": "http://169.254.169.254/", "title": "meta", "description": "x"},
                {"title": "no url"},
                "garbage",
            ]},
        })
    svc = make_service(handler)
    hits = svc.search("cotton wholesalers Germany")
    assert [h.url for h in hits] == ["https://shop.example.de/about"]
    assert svc.usage()["search_credits"] == 15


def test_search_budget_enforced():
    svc = make_service(lambda r: httpx.Response(200, json={"result": {"links": []}}))
    svc.search("query one")
    svc.search("query two")
    with pytest.raises(BudgetExceededError):
        svc.search("query three")


def test_retry_on_503_then_success():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"result": {"links": []}})
    svc = make_service(handler)
    assert svc.search("cotton wholesalers") == []
    assert calls["n"] == 2


def test_rate_limit_gives_up_after_limited_retries():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        return httpx.Response(429)
    svc = make_service(handler)
    with pytest.raises(OlostepError):
        svc.search("cotton wholesalers")
    assert calls["n"] == 3  # 1 attempt + 2 retries, no more


def test_timeout_is_handled_safely():
    def handler(request):
        raise httpx.ReadTimeout("slow")
    svc = make_service(handler)
    with pytest.raises(OlostepError) as exc:
        svc.search("cotton wholesalers")
    assert FAKE_KEY not in str(exc.value)


def test_auth_error_is_not_retried_and_leaks_no_key():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        return httpx.Response(401, json={"error": f"bad key {FAKE_KEY}"})
    svc = make_service(handler)
    with pytest.raises(OlostepAuthError) as exc:
        svc.search("cotton wholesalers")
    assert calls["n"] == 1
    assert FAKE_KEY not in str(exc.value)


def test_scrape_success_extracts_markdown():
    def handler(request):
        assert b"url_to_scrape" in request.content
        return httpx.Response(200, json={"result": {"markdown_content": "# About us\nWe sell T-shirts."}})
    page = make_service(handler).scrape("https://shop.example.de/about")
    assert page.ok and "T-shirts" in page.markdown


def test_scrape_blocks_private_url_without_calling_api():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, json={})
    svc = make_service(handler)
    page = svc.scrape("http://127.0.0.1/secret")
    assert page.ok is False and "Blocked" in page.error
    assert calls["n"] == 0
    assert svc.usage()["scrape_calls"] == 0


def test_scrape_malformed_response_is_handled():
    svc = make_service(lambda r: httpx.Response(200, json={"result": {"markdown_content": None}}))
    page = svc.scrape("https://shop.example.de/")
    assert page.ok is False


def test_scrape_budget_enforced():
    svc = make_service(lambda r: httpx.Response(200, json={"result": {"markdown_content": "hello"}}))
    svc.scrape("https://a.example.de/")
    svc.scrape("https://b.example.de/")
    with pytest.raises(BudgetExceededError):
        svc.scrape("https://c.example.de/")

def test_scrape_keeps_text_beyond_15000_chars():
    long_md = ("menu " * 5000) + " service@shop.de"
    svc = make_service(lambda r: httpx.Response(200, json={"result": {"markdown_content": long_md}}))
    page = svc.scrape("https://shop.example.de/")
    assert page.ok and page.markdown.endswith("service@shop.de")        