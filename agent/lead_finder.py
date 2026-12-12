"""Lead finder agent: Search -> Clean -> Scrape -> Extract contacts.

Plain, transparent Python (no LLM here). Each step is a small function so the
workflow is easy to explain, test and demo.
"""
import logging
from datetime import datetime, timezone
from typing import Callable, Protocol

from pydantic import BaseModel, Field

from config import Settings, settings as default_settings
from models.schemas import ExportQuery, ScrapedPage, SearchHit
from services.olostep_service import (
    BudgetExceededError, OlostepAuthError, OlostepError, OlostepService,
)
from services.security_service import detect_injection, redact_secrets
from utils.contact_extractor import ContactInfo, extract_contacts
from utils.data_cleaner import CompanyCandidate, clean_hits

logger = logging.getLogger("exportmate.lead_finder")

BUYER_WORDS = {
    "Retailers": "retailers",
    "Wholesalers": "wholesalers",
    "Distributors": "distributors",
    "Importers": "importers",
}

ProgressFn = Callable[[str, float], None]


class SearchScrapeService(Protocol):
    """What the lead finder needs from an Olostep-like service (easy to fake in tests)."""
    def search(self, query: str) -> list[SearchHit]: ...
    def scrape(self, url: str) -> ScrapedPage: ...
    def usage(self) -> dict[str, int]: ...


class ResearchedCompany(BaseModel):
    """One company after search + scrape + contact extraction (not yet AI-analysed)."""
    candidate: CompanyCandidate
    page: ScrapedPage
    contacts: ContactInfo
    injection_flags: list[str] = Field(default_factory=list)
    verification_status: str = "Not verified"


class LeadResearchResult(BaseModel):
    queries: list[str]
    companies: list[ResearchedCompany] = Field(default_factory=list)
    cleaning_stats: dict[str, int] = Field(default_factory=dict)
    usage: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    researched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def build_search_queries(query: ExportQuery, limit: int) -> list[str]:
    """Create search queries from the user's form. Templates only: no LLM, no surprises."""
    base = query.product_category or query.product_name
    queries = [f"{base} {BUYER_WORDS[b]} in {query.country}" for b in query.buyer_types]
    if query.product_category and query.product_category != query.product_name:
        first = BUYER_WORDS[query.buyer_types[0]]
        queries.append(f"{query.product_name} {first} in {query.country}")
    unique = list(dict.fromkeys(queries))  # remove duplicates, keep order
    return unique[:max(1, limit)]

def _enrich_from_contact_page(
    svc: SearchScrapeService,
    cand: CompanyCandidate,
    page: ScrapedPage,
    contacts: ContactInfo,
    flags: list[str],
    warnings: list[str],
) -> tuple[ContactInfo, list[str]]:
    """If the main page had no email/phone, read the company's own contact/imprint page."""
    url = contacts.contact_page_url
    if contacts.emails or contacts.phones or not url or url == page.url:
        return contacts, flags

    try:
        cpage = svc.scrape(url)
    except BudgetExceededError:
        msg = "Scrape limit reached, so some contact pages were not checked."
        if msg not in warnings:
            warnings.append(msg)
        return contacts, flags
    if not cpage.ok:
        return contacts, flags

    extra = extract_contacts(cpage.markdown, cpage.url, cand.domain)
    flags = sorted(set(flags) | set(detect_injection(cpage.markdown)))
    skipped = contacts.skipped_emails + extra.skipped_emails
    if extra.emails or extra.phones:
        return ContactInfo(
            emails=extra.emails, phones=extra.phones, contact_page_url=url,
            source_url=cpage.url, skipped_emails=skipped,
        ), flags
    return contacts.model_copy(update={"skipped_emails": skipped}), flags


def find_leads(
    query: ExportQuery,
    service: SearchScrapeService | None = None,
    config: Settings = default_settings,
    progress: ProgressFn | None = None,
) -> LeadResearchResult:
    """Run the full discovery workflow for one validated ExportQuery."""
    own_service = service is None
    svc: SearchScrapeService = service or OlostepService(config=config)

    def report(message: str, fraction: float) -> None:
        if progress:
            progress(message, min(max(fraction, 0.0), 1.0))

    try:
        warnings: list[str] = []
        queries = build_search_queries(query, config.max_search_queries)

        # ---- Step 1: search -------------------------------------------------
        hits: list[SearchHit] = []
        for i, q in enumerate(queries):
            report(f"Searching: {q}", 0.05 + 0.30 * i / len(queries))
            try:
                hits.extend(svc.search(q))
            except BudgetExceededError:
                warnings.append("Search limit reached, so the remaining queries were skipped.")
                break
            except OlostepAuthError:
                raise  # fatal: retrying cannot help
            except OlostepError as exc:
                warnings.append(redact_secrets(f"Search failed for '{q}': {exc}"))

        if not hits:
            warnings.append("No search results were found. Try different wording or another country.")
            return LeadResearchResult(queries=queries, usage=svc.usage(), warnings=warnings)

        # ---- Step 2: clean --------------------------------------------------
        report("Cleaning results (duplicates, marketplaces, directories)...", 0.40)
        limit = min(query.max_leads, config.max_leads_per_run, config.max_scrapes_per_run)
        candidates, stats = clean_hits(hits, max_results=limit)

        # ---- Step 3 + 4: scrape each company, extract contacts --------------
        companies: list[ResearchedCompany] = []
        total = len(candidates)
        for i, cand in enumerate(candidates):
            report(f"Researching {cand.display_name} ({i + 1}/{total})", 0.45 + 0.50 * i / max(total, 1))
            try:
                page = svc.scrape(cand.scrape_url)
            except BudgetExceededError:
                warnings.append("Scrape limit reached, so the remaining companies were skipped.")
                break

            if page.ok:
                contacts = extract_contacts(page.markdown, page.url, cand.domain)
                flags = detect_injection(page.markdown)
                contacts, flags = _enrich_from_contact_page(svc, cand, page, contacts, flags, warnings)
                status = "Website content retrieved"
                if flags:
                    # Log only the domain and flag names, never the page content.
                    logger.warning("instruction-like text on %s: %s", cand.domain, flags)
            else:
                contacts = ContactInfo(source_url=page.url)
                flags = []
                status = "Not verified (page could not be retrieved)"

            companies.append(ResearchedCompany(
                candidate=cand, page=page, contacts=contacts,
                injection_flags=flags, verification_status=status,
            ))

        report("Research complete.", 1.0)
        return LeadResearchResult(
            queries=queries, companies=companies, cleaning_stats=stats,
            usage=svc.usage(), warnings=warnings,
        )
    finally:
        if own_service and hasattr(svc, "close"):
            svc.close()  # type: ignore[attr-defined]