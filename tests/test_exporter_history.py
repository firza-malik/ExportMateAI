import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from agent.buyer_analyzer import AnalyzedLead
from agent.email_generator import EmailDraft, EmailResult
from agent.lead_finder import ResearchedCompany
from models.analysis import BuyerAnalysis, Evidence
from models.schemas import ExportQuery, ScrapedPage
from services.history_service import HistoryStore
from utils.contact_extractor import ContactInfo
from utils.data_cleaner import CompanyCandidate
from utils.exporter import leads_to_dataframe, safe_cell, to_csv_bytes

NOW = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)


def make_query(product="Cotton T-shirts") -> ExportQuery:
    return ExportQuery(product_name=product, country="Germany", buyer_types=["Retailers"],
                       business_description="Pakistani cotton T-shirt manufacturer in Lahore.")


def make_lead(domain="shop-one.de", category="Highly Relevant", statement="Sells cotton T-shirts",
              emails=None, phones=None) -> AnalyzedLead:
    url = f"https://{domain}/about"
    cand = CompanyCandidate(domain=domain, display_name=domain.split(".")[0].title(),
                            scrape_url=url, homepage=f"https://{domain}/", source_urls=[url])
    company = ResearchedCompany(
        candidate=cand, page=ScrapedPage(url=url, ok=True, markdown="text"),
        contacts=ContactInfo(emails=emails or [], phones=phones or [], source_url=url))
    analysis = BuyerAnalysis(
        score=85, match_category=category, status="Potential buyer (unverified)",
        company_role="buyer", business_category="Apparel retailer",
        products_found=["Cotton T-shirts"], explanation="Sells T-shirts.", confidence="High",
        evidence=[Evidence(statement=statement, quote="q", source_url=url, quote_verified=True)])
    return AnalyzedLead(company=company, analysis=analysis)


# ---------------------------------------------------------------- exporter
def test_safe_cell_rules():
    assert safe_cell("=1+1") == "'=1+1"
    assert safe_cell("@SUM(A1)") == "'@SUM(A1)"
    assert safe_cell("+1+1") == "'+1+1"
    assert safe_cell("+49 40 1234567") == "+49 40 1234567"     # real phone numbers stay readable
    assert safe_cell("info@shop.de") == "info@shop.de"
    assert safe_cell("") == "" and safe_cell(5) == 5


def test_csv_blocks_formula_injection():
    lead = make_lead(statement='=HYPERLINK("http://evil.example","x")')
    text = to_csv_bytes(leads_to_dataframe([lead], "Germany", NOW)).decode("utf-8-sig")
    assert "'=HYPERLINK" in text
    assert '"=HYPERLINK' not in text and ",=HYPERLINK" not in text


def test_csv_keeps_phone_numbers_and_marks_missing_contacts():
    with_phone = make_lead(phones=["+49 40 1234567"], emails=["info@shop-one.de"])
    without = make_lead(domain="two-shop.de")
    text = to_csv_bytes(leads_to_dataframe([with_phone, without], "Germany", NOW)).decode("utf-8-sig")
    assert "+49 40 1234567" in text and "'+49" not in text
    assert "info@shop-one.de" in text
    assert "Not Found" in text


def test_dataframe_has_score_note_and_email_draft():
    lead = make_lead()
    draft = EmailDraft(company_domain="shop-one.de", subject="Hello", body="Body text here")
    df = leads_to_dataframe([lead], "Germany", NOW, {"shop-one.de": EmailResult(company_domain="shop-one.de", draft=draft)})
    row = df.iloc[0]
    assert row["Relevance Score"] == 85 and row["Match Category"] == "Highly Relevant"
    assert "not confirmed" in row["Note"].lower()
    assert row["Email Draft (for human review)"].startswith("Subject: Hello")


# ----------------------------------------------------------------- history
def test_history_is_scoped_per_session(tmp_path):
    store = HistoryStore(tmp_path / "h.db")
    run_a = store.save_run("session-a", make_query(), [make_lead()], NOW)
    store.save_run("session-b", make_query(), [make_lead("other-shop.de")], NOW)

    assert [r["id"] for r in store.list_runs("session-a")] == [run_a]
    assert store.list_runs("session-a")[0]["n_relevant"] == 1
    assert store.get_leads("session-b", run_a) == []             # cannot read another session's run
    assert store.get_leads("session-a", run_a)[0]["domain"] == "shop-one.de"


def test_clear_removes_only_this_sessions_history(tmp_path):
    store = HistoryStore(tmp_path / "h.db")
    store.save_run("session-a", make_query(), [make_lead()], NOW)
    store.save_run("session-b", make_query(), [make_lead()], NOW)
    assert store.clear("session-a") == 1
    assert store.list_runs("session-a") == []
    assert len(store.list_runs("session-b")) == 1


def test_history_stores_no_page_text(tmp_path):
    path = tmp_path / "h.db"
    HistoryStore(path)
    with closing(sqlite3.connect(path)) as conn:
        cols = {r[1].lower() for t in ("runs", "run_leads")
                for r in conn.execute(f"PRAGMA table_info({t})")}
    assert not any("markdown" in c or "content" in c or "quote" in c or "draft" in c for c in cols)


def test_sql_metacharacters_in_input_are_harmless(tmp_path):
    store = HistoryStore(tmp_path / "h.db")
    store.save_run("s'; DROP TABLE runs;--", make_query("x'); DROP TABLE runs;--"), [make_lead()], NOW)
    runs = store.list_runs("s'; DROP TABLE runs;--")
    assert len(runs) == 1 and runs[0]["product"].startswith("x')")