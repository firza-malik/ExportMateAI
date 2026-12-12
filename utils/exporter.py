"""Results table + CSV export, with spreadsheet-formula-injection protection.

Website text and AI output are untrusted. A cell that starts with = + - @ can run as a
formula when the CSV is opened in Excel, so such cells get a leading apostrophe.
"""
import re
from datetime import datetime

import pandas as pd

from agent.buyer_analyzer import AnalyzedLead
from agent.email_generator import EmailResult

NOTE = ("Potential buyer (not confirmed). AI-generated analysis of public web pages; "
        "verify everything before contacting the company.")
_PHONE_LIKE = re.compile(r"^[+\-]?[\d\s().\-/]+$")


def safe_cell(value):
    """Neutralise values that a spreadsheet could treat as a formula."""
    if not isinstance(value, str) or not value:
        return value
    if value.startswith(("\t", "\r")):
        return "'" + value
    stripped = value.lstrip()
    first = stripped[:1]
    if first in ("=", "@"):
        return "'" + value
    if first in ("+", "-") and not _PHONE_LIKE.match(stripped):
        return "'" + value
    return value


def _join(items: list[str], empty: str = "Not Found") -> str:
    return ", ".join(items) if items else empty


def leads_to_dataframe(leads: list[AnalyzedLead], country: str, researched_at: datetime,
                       emails: dict[str, EmailResult] | None = None) -> pd.DataFrame:
    """One row per researched company (raw values; call to_csv_bytes for the safe export)."""
    emails = emails or {}
    stamp = researched_at.strftime("%Y-%m-%d %H:%M UTC")
    rows = []
    for lead in leads:
        c = lead.company
        cand = c.candidate
        a = lead.analysis
        result = emails.get(cand.domain)
        draft = result.draft if result else None
        sources = sorted({e.source_url for e in a.evidence}) if a and a.evidence else [cand.homepage]
        rows.append({
            "Company": cand.display_name,
            "Domain": cand.domain,
            "Website": cand.homepage,
            "Target Country": country,
            "Business Category": a.business_category if a and a.business_category else "Not Found",
            "Products": "; ".join(a.products_found) if a and a.products_found else "Not Found",
            "Relevance Score": a.score if a else 0,
            "Match Category": a.match_category if a else "Not analysed",
            "Status": a.status if a else (lead.error or "Not analysed"),
            "Company Role": a.company_role if a else "unclear",
            "Confidence": a.confidence if a else "Low",
            "Explanation (AI)": a.explanation if a else "",
            "Supporting Evidence": "; ".join(
                f"{e.statement} [{'verified' if e.quote_verified else 'unverified'}]" for e in a.evidence
            ) if a and a.evidence else "None",
            "Source URLs": " | ".join(sources),
            "Public Emails": _join(c.contacts.emails),
            "Public Phones": _join(c.contacts.phones),
            "Contact Page": c.contacts.contact_page_url or "Not Found",
            "Verification Status": c.verification_status,
            "Researched At": stamp,
            "Email Draft (for human review)": draft.full_text() if draft else "",
            "Note": NOTE,
        })
    return pd.DataFrame(rows)


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    """CSV (UTF-8 with BOM so Excel reads it correctly) with formula-injection protection."""
    return df.map(safe_cell).to_csv(index=False).encode("utf-8-sig")