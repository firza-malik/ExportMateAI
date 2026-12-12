"""Developer tool: compare two scrape modes for ONE url, with NO size cap.
Usage: python debug_contacts.py https://clubmartin.com/Imprint
Costs 2 scrapes. Not part of the app (it calls the service's internal _post on purpose).
"""
import re
import sys
from urllib.parse import urlsplit

from services.olostep_service import OlostepError, OlostepService
from services.security_service import UnsafeURLError, validate_public_url
from utils.contact_extractor import extract_contacts
from utils.data_cleaner import registrable_domain

KEYWORDS = re.compile(r"@|\(at\)|\[at\]|\btel|phone|\bfon\b|mobil|whatsapp|e-?mail", re.I)


def fetch(svc: OlostepService, url: str, extra: dict) -> str:
    payload = {"url_to_scrape": url, "formats": ["markdown"], **extra}
    data = svc._post("/v1/scrapes", payload)
    md = (data.get("result") or {}).get("markdown_content")
    return md if isinstance(md, str) else ""


def report(label: str, md: str, url: str, domain: str) -> None:
    print(f"\n=== {label} ===")
    print("total chars (uncapped):", len(md))
    print("contacts in FIRST 15000:", extract_contacts(md[:15000], url, domain))
    print("contacts in LAST 15000: ", extract_contacts(md[-15000:], url, domain))
    lines = [ln.strip()[:160] for ln in md.splitlines() if ln.strip() and KEYWORDS.search(ln)]
    print("contact-like lines:", len(lines))
    for ln in lines[:8]:
        print("  >", ln)


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python debug_contacts.py <url>")
        return
    try:
        url = validate_public_url(sys.argv[1])
    except UnsafeURLError as exc:
        print("Blocked:", exc)
        return
    domain = registrable_domain(urlsplit(url).hostname or "")
    svc = OlostepService()
    try:
        report("A: our current request (no remove_css_selectors)", fetch(svc, url, {}), url, domain)
        report("B: remove_css_selectors = none", fetch(svc, url, {"remove_css_selectors": "none"}), url, domain)
    except OlostepError as exc:
        print("Olostep error:", exc)


if __name__ == "__main__":
    main()