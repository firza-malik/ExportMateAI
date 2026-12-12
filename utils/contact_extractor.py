"""Extract PUBLIC business contact details from scraped page text.

Privacy-first rules:
- Regex only: we return text that literally appears on the page. Nothing is guessed.
- Emails must belong to the company (same domain, or the same brand name on another
  TLD such as clubmartin.com / clubmartin.de). Generic role addresses (info@, sales@...)
  are kept by default; personal-looking addresses are skipped unless include_personal=True.
- Results are capped, and every item comes from the page at `source_url`.
"""
import re
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, Field

from models.schemas import MAX_PAGE_CHARS
from services.security_service import is_safe_url, sanitize_untrusted_text
from utils.data_cleaner import normalize_url, registrable_domain

MAX_EMAILS = 3
MAX_PHONES = 3

EMAIL_RE = re.compile(
    r"(?<![\w.+\-])[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,24}(?!\w)"
)

# Role-based (non-personal) mailbox names, English + German.
GENERIC_LOCALS = {
    "info", "contact", "kontakt", "sales", "vertrieb", "verkauf", "einkauf", "office",
    "mail", "hello", "hallo", "service", "support", "kundenservice", "customerservice",
    "export", "import", "order", "orders", "bestellung", "anfrage", "enquiries",
    "enquiry", "inquiry", "wholesale", "b2b", "shop", "team", "post",
    "purchasing", "procurement",
}

# Phone numbers: only accept (a) tel: links, (b) numbers starting with +, or
# (c) numbers right after a label like "Tel", "Phone", "Telefon". This avoids
# mistaking dates, prices and IDs for phone numbers.
_SEP = r"[ \t\u00a0().\-/]"
INTL_PHONE_RE = re.compile(r"(?<![\w+])\+\d{1,3}" + _SEP + r"*\d(?:" + _SEP + r"*\d){6,13}")
LABELED_PHONE_RE = re.compile(
    r"\b(?:tel(?:efon|ephone)?|phone|fon|mobil(?:e)?|whatsapp)\b\.?[\s:*_\-|]{0,6}"
    r"(\+?\(?\d[\d \t\u00a0().\-/]{6,20}\d)",
    re.I,
)
TEL_LINK_RE = re.compile(r"tel:(\+?[\d \u00a0.\-]{7,25})", re.I)

# Markdown links [label](url). The (?<!!) skips images: ![alt](src)
LINK_RE = re.compile(r'(?<!!)\[([^\]]{0,200})\]\(([^)\s]{1,2048})(?:\s+"[^"]*")?\)')
# Lower index = more preferred.
CONTACT_WORD_GROUPS = (
    ("contact", "kontakt"),
    ("impressum", "imprint", "legal-notice", "legal notice"),
)


class ContactInfo(BaseModel):
    """Public contact details found on ONE scraped page. Empty means 'Not Found'."""
    emails: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    contact_page_url: str = ""
    source_url: str = ""          # the page these details came from (for verification)
    skipped_emails: int = 0       # other-domain or personal-looking addresses we ignored

    def has_any(self) -> bool:
        return bool(self.emails or self.phones or self.contact_page_url)


def _clean_phone(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip(" .-/")


def _find_phones(text: str) -> list[str]:
    raw = TEL_LINK_RE.findall(text) + INTL_PHONE_RE.findall(text) + LABELED_PHONE_RE.findall(text)
    phones: list[str] = []
    seen: set[str] = set()
    for item in raw:
        digits = re.sub(r"\D", "", item)
        if not 8 <= len(digits) <= 15 or digits in seen:
            continue
        seen.add(digits)
        phones.append(_clean_phone(item))
        if len(phones) >= MAX_PHONES:
            break
    return phones


def _same_company(email_domain: str, company_domain: str) -> bool:
    """Same registrable domain, or the same brand name on another TLD
    (clubmartin.com vs clubmartin.de). Short or different names never match."""
    a, b = registrable_domain(email_domain), company_domain.lower()
    if a == b:
        return True
    label_a, label_b = a.split(".")[0], b.split(".")[0]
    return len(label_a) >= 4 and label_a == label_b


def _find_emails(text: str, company_domain: str, include_personal: bool) -> tuple[list[str], int]:
    emails: list[str] = []
    seen: set[str] = set()
    skipped = 0
    for match in EMAIL_RE.findall(text):
        email = match.lower().strip(".")
        if email in seen:
            continue
        seen.add(email)
        local, _, domain = email.partition("@")
        if not _same_company(domain, company_domain):
            skipped += 1          # not the company's own address
            continue
        if not include_personal and re.split(r"[._\-]", local)[0] not in GENERIC_LOCALS:
            skipped += 1          # looks personal, so we don't collect it
            continue
        if len(emails) < MAX_EMAILS:
            emails.append(email)
    return emails, skipped


def _find_contact_page(text: str, page_url: str, company_domain: str) -> str:
    best_rank, best_url = len(CONTACT_WORD_GROUPS), ""
    for label, href in LINK_RE.findall(text):
        try:
            full = urljoin(page_url, href.strip())
        except ValueError:
            continue
        if not full.lower().startswith(("http://", "https://")):
            continue
        if not is_safe_url(full, resolve_dns=False):
            continue
        parts = urlsplit(full)
        if registrable_domain(parts.hostname or "") != company_domain:
            continue  # never follow a "contact" link to a different site
        haystack = f"{label} {parts.path}".lower()
        for rank, words in enumerate(CONTACT_WORD_GROUPS):
            if rank < best_rank and any(w in haystack for w in words):
                best_rank, best_url = rank, normalize_url(full)
                break
    return best_url


def extract_contacts(markdown: str, page_url: str, company_domain: str,
                     include_personal: bool = False) -> ContactInfo:
    """Find public business contacts in scraped markdown from `page_url`."""
    text = sanitize_untrusted_text(markdown, MAX_PAGE_CHARS)
    domain = company_domain.lower().strip()
    emails, skipped = _find_emails(text, domain, include_personal)
    return ContactInfo(
        emails=emails,
        phones=_find_phones(text),
        contact_page_url=_find_contact_page(text, page_url, domain),
        source_url=page_url,
        skipped_emails=skipped,
    )