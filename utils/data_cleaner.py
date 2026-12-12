"""Clean raw Olostep search hits into unique company candidates.

Steps: validate URL -> normalize -> drop duplicate URLs -> group by domain ->
flag marketplaces/directories/social sites -> pick the best page per company -> cap results.
"""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

from pydantic import BaseModel, Field

from models.schemas import SearchHit
from services.security_service import is_safe_url

TRACKING_PARAMS = {"gclid", "fbclid", "msclkid", "ref", "mc_cid", "mc_eid"}

# Simple heuristic (no public-suffix list): common two-part TLDs.
MULTI_PART_TLDS = {"co.uk", "org.uk", "com.au", "co.nz", "com.pk", "co.in",
                   "com.br", "co.jp", "com.tr", "com.mx", "co.za", "com.sg"}

# Sites that are NOT a company's own website. Excluded by default.
NON_COMPANY_DOMAINS = {
    # marketplaces
    "merkandi.com": "marketplace", "alibaba.com": "marketplace", "aliexpress.com": "marketplace",
    "amazon.com": "marketplace", "amazon.de": "marketplace", "amazon.co.uk": "marketplace",
    "ebay.com": "marketplace", "ebay.de": "marketplace", "etsy.com": "marketplace",
    "dhgate.com": "marketplace", "made-in-china.com": "marketplace",
    "globalsources.com": "marketplace", "tradekey.com": "marketplace", "ec21.com": "marketplace",
    # business directories / review sites
    "europages.com": "directory", "europages.de": "directory", "kompass.com": "directory",
    "yellowpages.com": "directory", "gelbeseiten.de": "directory", "yelp.com": "directory",
    "trustpilot.com": "directory",
    # social media
    "linkedin.com": "social", "facebook.com": "social", "instagram.com": "social",
    "twitter.com": "social", "x.com": "social", "youtube.com": "social",
    "tiktok.com": "social", "pinterest.com": "social",
    # reference / forums
    "fibre2fashion.com": "directory", "tradeindia.com": "directory",
    "indiamart.com": "directory", "exporthub.com": "directory",
    "wikipedia.org": "reference", "reddit.com": "reference", "quora.com": "reference",
}

GOOD_PATH_WORDS = ("about", "ueber-uns", "uber-uns", "über-uns", "company", "unternehmen",
                   "products", "produkte", "sortiment", "wholesale", "grosshandel", "großhandel")
BAD_PATH_WORDS = ("imprint", "impressum", "privacy", "datenschutz", "terms", "agb",
                  "login", "cart", "account", "legal", "cookie", "warenkorb")


class CompanyCandidate(BaseModel):
    """One unique company website found by search (not yet scraped or analysed)."""
    domain: str
    display_name: str          # derived from the domain, NOT a verified company name
    scrape_url: str            # best page to scrape for this company
    homepage: str
    title: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=1500)   # search snippet only
    source_urls: list[str] = Field(default_factory=list)    # all pages seen for this domain
    source_queries: list[str] = Field(default_factory=list)
    site_type: str = "unclassified"   # unclassified | marketplace | directory | social | reference


def _squash(text: str, limit: int) -> str:
    """Collapse whitespace and cap length."""
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def normalize_url(url: str) -> str:
    """Lowercase scheme/host, drop default ports, fragment, tracking params, trailing slash."""
    p = urlsplit(url.strip())
    scheme = p.scheme.lower()
    host = (p.hostname or "").lower()
    if ":" in host:  # IPv6 literal needs its brackets back
        host = f"[{host}]"
    port = p.port
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"
    path = p.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    kept = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]
    query = urlencode(kept)
    return f"{scheme}://{host}{path}" + (f"?{query}" if query else "")

def registrable_domain(host: str) -> str:
    """Approximate 'company domain': shop.example.de -> example.de (heuristic)."""
    host = host.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) < 2:
        return host
    if len(parts) >= 3 and ".".join(parts[-2:]) in MULTI_PART_TLDS:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _display_name(domain: str) -> str:
    """'my-fashion-shop.de' -> 'My Fashion Shop' (a label, not a verified name)."""
    return domain.split(".")[0].replace("-", " ").replace("_", " ").title()


def _page_priority(path: str) -> int:
    """Higher is better for describing the company itself."""
    p = path.lower()
    if any(w in p for w in BAD_PATH_WORDS):
        return -3
    if p in ("", "/"):
        return 3
    if any(w in p for w in GOOD_PATH_WORDS):
        return 2
    return 0


def clean_hits(hits: list[SearchHit], max_results: int = 10,
               include_non_company: bool = False) -> tuple[list[CompanyCandidate], dict[str, int]]:
    """Turn raw search hits into unique company candidates plus cleaning stats."""
    stats = {"input": len(hits), "invalid_url": 0, "duplicate_url": 0,
             "non_company_excluded": 0, "merged_same_domain": 0}

    seen: set[str] = set()
    groups: dict[str, list[tuple[int, SearchHit, str]]] = {}  # insertion order = search rank
    for rank, hit in enumerate(hits):
        # DNS was already checked in the Olostep service; here we only re-check the shape.
        if not is_safe_url(hit.url, resolve_dns=False):
            stats["invalid_url"] += 1
            continue
        norm = normalize_url(hit.url)
        if norm in seen:
            stats["duplicate_url"] += 1
            continue
        seen.add(norm)
        domain = registrable_domain(urlsplit(norm).hostname or "")
        if not domain:
            stats["invalid_url"] += 1
            continue
        groups.setdefault(domain, []).append((rank, hit, norm))

    candidates: list[CompanyCandidate] = []
    for domain, items in groups.items():
        site_type = NON_COMPANY_DOMAINS.get(domain, "unclassified")
        if site_type != "unclassified" and not include_non_company:
            stats["non_company_excluded"] += 1
            continue

        stats["merged_same_domain"] += len(items) - 1
        rank, best_hit, best_url = max(
            items, key=lambda t: (_page_priority(urlsplit(t[2]).path), -t[0]))
        parts = urlsplit(best_url)
        candidates.append(CompanyCandidate(
            domain=domain,
            display_name=_display_name(domain),
            scrape_url=best_url,
            homepage=f"{parts.scheme}://{parts.netloc}/",
            title=_squash(best_hit.title, 300),
            description=_squash(best_hit.description, 1500),
            source_urls=[t[2] for t in items],
            source_queries=sorted({t[1].source_query for t in items if t[1].source_query}),
            site_type=site_type,
        ))
        if len(candidates) >= max_results:
            break

    return candidates, stats