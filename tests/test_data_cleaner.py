from models.schemas import SearchHit
from utils.data_cleaner import clean_hits, normalize_url, registrable_domain


def hit(url: str, title: str = "T", desc: str = "D") -> SearchHit:
    return SearchHit(url=url, title=title, description=desc)


def test_normalize_strips_tracking_fragment_and_slash():
    assert normalize_url("https://Shop.example.de/about/?utm_source=x&id=5#top") == \
        "https://shop.example.de/about?id=5"


def test_duplicate_url_variants_removed():
    cands, stats = clean_hits([hit("https://shop.example.de/about/"),
                               hit("https://shop.example.de/about?utm_campaign=a")])
    assert len(cands) == 1
    assert stats["duplicate_url"] == 1


def test_same_domain_merged_and_about_page_preferred():
    cands, stats = clean_hits([hit("https://clubmartin.com/Imprint"),
                               hit("https://clubmartin.com/About-us")])
    assert len(cands) == 1
    assert cands[0].scrape_url.endswith("/About-us")
    assert len(cands[0].source_urls) == 2
    assert stats["merged_same_domain"] == 1


def test_marketplace_excluded_by_default():
    cands, stats = clean_hits([hit("https://merkandi.com/products/x"),
                               hit("https://shop.example.de/")])
    assert [c.domain for c in cands] == ["example.de"]
    assert stats["non_company_excluded"] == 1


def test_marketplace_included_when_requested():
    cands, _ = clean_hits([hit("https://merkandi.com/products/x"),
                           hit("https://shop.example.de/")], include_non_company=True)
    assert {c.site_type for c in cands} == {"marketplace", "unclassified"}


def test_unsafe_urls_dropped():
    cands, stats = clean_hits([hit("http://localhost/x"), hit("https://shop.example.de/")])
    assert len(cands) == 1
    assert stats["invalid_url"] == 1


def test_max_results_cap():
    hits = [hit(f"https://shop{i}-store.de/") for i in range(5)]
    cands, _ = clean_hits(hits, max_results=3)
    assert len(cands) == 3


def test_registrable_domain_handles_subdomains_and_two_part_tlds():
    assert registrable_domain("www.shop.example.co.uk") == "example.co.uk"
    assert registrable_domain("a.b.example.com") == "example.com"


def test_display_name_comes_from_domain():
    cands, _ = clean_hits([hit("https://www.my-fashion-shop.de/")])
    assert cands[0].display_name == "My Fashion Shop"


def test_whitespace_in_title_is_cleaned():
    cands, _ = clean_hits([hit("https://shop.example.de/", title="  Hello \n  World  ", desc="")])
    assert cands[0].title == "Hello World"

def test_default_port_removed():
    assert normalize_url("https://www.restposten.de:443/p/x.html") == "https://www.restposten.de/p/x.html"
    assert normalize_url("http://example.de:80/") == "http://example.de/"
    assert normalize_url("https://example.de:8443/") == "https://example.de:8443/"    
def test_trade_portal_excluded():
    cands, stats = clean_hits([hit("https://www.fibre2fashion.com/garments/t-shirt-buyers-1"),
                               hit("https://shop.example.de/")])
    assert [c.domain for c in cands] == ["example.de"]
    assert stats["non_company_excluded"] == 1    