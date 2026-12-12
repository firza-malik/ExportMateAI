"""ExportMate AI: Streamlit dashboard (single file).

Security notes:
- Website text and AI output are untrusted. They are shown with st.text (plain text), or
  through md_escape() where bold is needed. They are never rendered as HTML.
- unsafe_allow_html is used only for the static CSS, the filter pills (escaped) and the custom logo SVG.
- Scraped page text is dropped from memory right after analysis.
- Nothing is ever sent by this app: email drafts are for human review only.
"""
import base64
import html
import logging
import re
import sqlite3
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from agent.buyer_analyzer import SUPPLIER_ROLES, AnalyzedLead, analyze_leads
from agent.email_generator import eligibility_problem, generate_emails
from agent.lead_finder import find_leads
from config import settings
from models.schemas import ALLOWED_BUYER_TYPES, ExportQuery
from services.history_service import HistoryStore
from services.llm_service import LLMAuthError, LLMError, LLMService
from services.olostep_service import OlostepAuthError, OlostepError, OlostepService
from services.security_service import check_and_count_run, redact_secrets
from utils.exporter import leads_to_dataframe, to_csv_bytes

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("exportmate.app")

# Logo File path for Favicon (agar aapke paas local png ho toh)
LOGO_FILE = Path(__file__).resolve().parent / "assets" / "olostep.png"

st.set_page_config(
    page_title="ExportMate AI",
    page_icon=str(LOGO_FILE) if LOGO_FILE.exists() else "🌍",
    layout="wide",
)

PAGES = ["Dashboard", "Find Buyers", "Buyer Research Results", "Buyer Details",
         "Email Generator", "Research History", "Security & Privacy"]
CATEGORIES = ["Highly Relevant", "Potentially Relevant", "Weak Match", "Insufficient Evidence"]
RELEVANT = ("Highly Relevant", "Potentially Relevant")
DISCLAIMER = ("Results are potential buyers, not confirmed buyers. Public information may be "
              "incomplete or outdated, and AI scores are estimates. Verify everything before "
              "contacting a company.")

COUNTRY_INFO = {
    "Germany": ("DE", 276), "United Kingdom": ("GB", 826), "France": ("FR", 250),
    "Netherlands": ("NL", 528), "Italy": ("IT", 380), "Spain": ("ES", 724),
    "Sweden": ("SE", 752), "Poland": ("PL", 616), "United States": ("US", 840),
    "Canada": ("CA", 124), "Australia": ("AU", 36), "United Arab Emirates": ("AE", 784),
    "Saudi Arabia": ("SA", 682), "Turkey": ("TR", 792), "Japan": ("JP", 392),
    "South Korea": ("KR", 410), "Brazil": ("BR", 76), "South Africa": ("ZA", 710),
}
COUNTRIES = list(COUNTRY_INFO)

WORLD_TOPO_URL = "https://cdn.jsdelivr.net/npm/vega-datasets@2/data/world-110m.json"
PIE_COLORS = ["#DBEAFE", "#93C5FD", "#60A5FA", "#2563EB", "#BEF264", "#86EFAC", "#FDBA74", "#CBD5E1"]

CSS = """
.stApp{background:#F4F7FB}
.em-pill{display:inline-block;border:2px solid #2563EB;color:#2563EB;background:#fff;border-radius:999px;padding:.3rem 1rem;margin:0 .45rem .5rem 0;font-weight:600;font-size:.92rem}
.em-pill-muted{border-color:#94A3B8;color:#64748B}
.em-saved{display:inline-block;background:#DBEAFE;color:#1D4ED8;border-radius:14px;padding:.45rem 1rem;font-weight:600}
div[data-testid="stVerticalBlockBorderWrapper"]{border-radius:18px;background:#fff}

/* ---- Sidebar Global ---- */
section[data-testid="stSidebar"]{
  background:linear-gradient(180deg,#FFFFFF 0%,#F8FAFC 100%);
  border-right:1px solid #E2E8F0;
}
section[data-testid="stSidebar"] > div{padding-top:1.2rem}

/* ---- Premium Brand Header ---- */
.em-brand-header {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 0 8px;
    margin-bottom: 6px;
}
.em-brand-logo {
    flex-shrink: 0;
}
.em-brand-text {
    display: flex;
    flex-direction: column;
}
.em-brand-name {
    font-size: 1.35rem;
    font-weight: 800;
    color: #0F172A;
    letter-spacing: -0.03em;
    line-height: 1.1;
}
.em-brand-sub {
    font-size: 0.65rem;
    font-weight: 600;
    color: #64748B;
    text-transform: uppercase;
    letter-spacing: 0.15em;
    margin-top: 3px;
}

/* ---- Minimalist Floating Tagline ---- */
.em-tagline-wrap {
    padding-left: 8px;
    margin-bottom: 24px;
}
.em-tagline-main {
    font-size: 0.85rem;
    font-weight: 700;
    color: #334155;
    letter-spacing: 0.01em;
    display: flex;
    align-items: center;
    gap: 6px;
}
.em-tagline-main::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    background-color: #2563EB;
    border-radius: 50%;
    box-shadow: 0 0 8px rgba(37, 99, 235, 0.4);
}
.em-tagline-sub {
    font-size: 0.75rem;
    font-weight: 500;
    color: #94A3B8;
    margin-top: 6px;
    margin-left: 12px;
    letter-spacing: 0.02em;
}

/* ---- Nav & Labels ---- */
.em-nav-label, .em-runs-label {
    font-size: 0.7rem;
    font-weight: 700;
    color: #94A3B8;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    margin: 0.25rem 0 0.45rem 0.15rem;
}
section[data-testid="stSidebar"] .stRadio label {
    padding: 0.5rem 0.65rem !important;
    border-radius: 10px;
    transition: background 0.15s ease;
    cursor: pointer;
}
section[data-testid="stSidebar"] .stRadio label:hover {
    background: #EFF6FF;
}
section[data-testid="stSidebar"] .stRadio label p {
    font-size: 0.92rem;
    font-weight: 600;
    color: #1E293B;
}

/* ---- Session Usage ---- */
.em-runs {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 0.6rem 0.9rem;
    margin-bottom: 0.45rem;
    display: flex;
    align-items: baseline;
    justify-content: space-between;
}
.em-runs-value {
    font-size: 1.45rem;
    font-weight: 800;
    color: #2563EB;
    line-height: 1;
}
.em-runs-value span {
    font-size: 0.78rem;
    font-weight: 600;
    color: #94A3B8;
    margin-left: 0.15rem;
}

/* ---- Disclaimer ---- */
.em-disclaimer {
    font-size: 0.72rem;
    color: #64748B;
    line-height: 1.5;
    padding: 0.8rem 0.9rem;
    background: #F1F5F9;
    border-radius: 10px;
    margin-top: 0.5rem;
}
"""
st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Custom Logo Loader (File or Premium Fallback SVG)
# ----------------------------------------------------------------------------
def render_olostep_logo(size: int = 48, uid: str = "1") -> str:
    """Returns a single-line HTML string for the logo to prevent Markdown code-block parsing."""
    if LOGO_FILE.exists():
        b64 = base64.b64encode(LOGO_FILE.read_bytes()).decode()
        return f'<img src="data:image/png;base64,{b64}" width="{size}" height="{size}" style="border-radius:10px; object-fit:cover;" />'
    
    svg = f'<svg width="{size}" height="{size}" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg"><rect width="48" height="48" rx="12" fill="url(#bg{uid})"/><path d="M24 12C17.3726 12 12 17.3726 12 24C12 30.6274 17.3726 36 24 36C30.6274 36 36 30.6274 36 24C36 17.3726 30.6274 12 24 12ZM24 14C29.5228 14 34 18.4772 34 24C34 29.5228 29.5228 34 24 34C18.4772 34 14 29.5228 14 24C14 18.4772 18.4772 14 24 14Z" fill="white" fill-opacity="0.9"/><path d="M14 24H34" stroke="white" stroke-width="2" stroke-linecap="round" stroke-opacity="0.9"/><path d="M24 14C24 14 29 18 29 24C29 30 24 34 24 34" stroke="white" stroke-width="2" stroke-linecap="round" stroke-opacity="0.9"/><path d="M24 14C24 14 19 18 19 24C19 30 24 34 24 34" stroke="white" stroke-width="2" stroke-linecap="round" stroke-opacity="0.9"/><defs><linearGradient id="bg{uid}" x1="0" y1="0" x2="48" y2="48" gradientUnits="userSpaceOnUse"><stop stop-color="#2563EB"/><stop offset="1" stop-color="#60A5FA"/></linearGradient></defs></svg>'
    return svg.replace("\n", "").strip()

def pill(text: object, muted: bool = False) -> str:
    cls = "em-pill em-pill-muted" if muted else "em-pill"
    return f'<span class="{cls}">{html.escape(str(text)[:60])}</span>'

def md_escape(text: object) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$&:])", r"\\\1", str(text))

def flag(country: str) -> str:
    code = COUNTRY_INFO.get(country, ("", 0))[0]
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in code) if code else "🌐"

def fmt_time(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M UTC") if value else "n/a"

@st.cache_resource
def get_history() -> HistoryStore:
    return HistoryStore()

def init_state() -> None:
    defaults = {"session_id": uuid.uuid4().hex, "page": "Dashboard", "query": None,
                "research": None, "leads": [], "emails": {}, "usage": {}, "run_count": 0,
                "history_saved": False}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)

def go_to(page: str) -> None:
    st.session_state["goto"] = page

def history_runs() -> list[dict]:
    try:
        return get_history().list_runs(st.session_state["session_id"])
    except sqlite3.Error as exc:
        logger.error("history read failed: %s", type(exc).__name__)
        return []

def lead_label(lead: AnalyzedLead) -> str:
    score = lead.analysis.score if lead.analysis else "-"
    return f"{lead.company.candidate.display_name} ({lead.company.candidate.domain}), score {score}"

def results_dataframe() -> pd.DataFrame:
    query = st.session_state["query"]
    research = st.session_state["research"]
    return leads_to_dataframe(st.session_state["leads"], query.country,
                              research.researched_at, st.session_state["emails"])

def country_totals(runs: list[dict], query, df: pd.DataFrame | None) -> dict[str, int]:
    totals: dict[str, int] = {}
    for r in runs:
        totals[r["country"]] = totals.get(r["country"], 0) + r["n_companies"]
    if not totals and df is not None and query is not None:
        totals[query.country] = len(df)
    return totals

def product_counts(df: pd.DataFrame) -> tuple[Counter, dict[str, str]]:
    counter: Counter = Counter()
    names: dict[str, str] = {}
    for cell in df["Products"]:
        if not isinstance(cell, str) or cell == "Not Found":
            continue
        seen: set[str] = set()
        for part in cell.split(";"):
            name = " ".join(part.split())
            key = name.casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            counter[key] += 1
            names.setdefault(key, name[:40])
    return counter, names

def draw_map(totals: dict[str, int]) -> None:
    values = [{"id": COUNTRY_INFO[c][1], "Country": c, "Companies": n}
              for c, n in totals.items() if c in COUNTRY_INFO]
    if not values:
        st.caption("These countries cannot be drawn on the map (only the listed countries can).")
        return
    world = {"url": WORLD_TOPO_URL, "format": {"type": "topojson", "feature": "countries"}}
    no_antarctica = {"filter": "datum.id != 10"}
    spec = {
        "height": 300,
        "projection": {"type": "naturalEarth1"},
        "layer": [
            {"data": world, "transform": [no_antarctica],
             "mark": {"type": "geoshape", "fill": "#E9EEF5", "stroke": "#FFFFFF", "strokeWidth": 0.5}},
            {"data": world,
             "transform": [no_antarctica,
                           {"lookup": "id", "from": {"data": {"values": values}, "key": "id",
                                                     "fields": ["Country", "Companies"]}},
                           {"filter": "isValid(datum.Companies)"}],
             "mark": {"type": "geoshape", "stroke": "#FFFFFF", "strokeWidth": 0.5},
             "encoding": {
                 "color": {"field": "Companies", "type": "quantitative", "legend": None,
                           "scale": {"domain": [0, max(v["Companies"] for v in values)],
                                     "range": ["#BFDBFE", "#2563EB"]}},
                 "tooltip": [{"field": "Country", "type": "nominal"},
                             {"field": "Companies", "type": "quantitative"}]}},
        ],
        "config": {"view": {"stroke": None}},
    }
    st.vega_lite_chart(spec=spec, use_container_width=True, theme=None)

def draw_product_pie(counter: Counter, names: dict[str, str]) -> None:
    top = counter.most_common(7)
    rest = sum(counter.values()) - sum(n for _, n in top)
    rows = [{"Product": names[k], "Companies": n} for k, n in top]
    if rest > 0:
        rows.append({"Product": "Other", "Companies": rest})
    spec = {
        "height": 250,
        "mark": {"type": "arc", "stroke": "#FFFFFF"},
        "encoding": {
            "theta": {"field": "Companies", "type": "quantitative"},
            "color": {"field": "Product", "type": "nominal", "scale": {"range": PIE_COLORS},
                      "legend": {"orient": "right", "title": None, "labelLimit": 170}},
            "tooltip": [{"field": "Product", "type": "nominal"},
                        {"field": "Companies", "type": "quantitative"}]},
        "config": {"view": {"stroke": None}},
    }
    st.vega_lite_chart(pd.DataFrame(rows), spec, use_container_width=True, theme=None)


# ----------------------------------------------------------------------------
# Research workflow
# ----------------------------------------------------------------------------
def run_research(query: ExportQuery) -> bool:
    if not check_and_count_run(st.session_state, settings.max_session_runs):
        st.error(f"This session reached its limit of {settings.max_session_runs} research runs. "
                 "The limit protects your API credits.")
        return False

    bar = st.progress(0.0, text="Starting research...")

    def set_bar(fraction: float, message: str) -> None:
        bar.progress(min(max(fraction, 0.0), 1.0), text=message[:100])

    olostep = OlostepService()
    llm = LLMService()
    try:
        research = find_leads(query, service=olostep, progress=lambda m, f: set_bar(0.6 * f, m))
        if not research.companies:
            bar.empty()
            for warning in research.warnings:
                st.warning(warning)
            st.session_state.update(query=query, research=research, leads=[], emails={},
                                    history_saved=False)
            return False
        leads = analyze_leads(llm, query, research, progress=lambda m, f: set_bar(0.6 + 0.4 * f, m))
    except OlostepAuthError:
        bar.empty()
        st.error("Olostep rejected the API key. Check OLOSTEP_API_KEY in your .env file.")
        return False
    except LLMAuthError:
        bar.empty()
        st.error("The AI service rejected the API key. Check LLM_API_KEY in your .env file.")
        return False
    except (OlostepError, LLMError) as exc:
        bar.empty()
        st.error(f"Research stopped: {redact_secrets(exc)}")
        return False
    except Exception as exc:
        bar.empty()
        logger.error("unexpected research error: %s", redact_secrets(repr(exc))[:300])
        st.error("Something went wrong during research. Please try again.")
        return False
    finally:
        olostep.close()
        llm.close()

    for lead in leads:
        lead.company.page.markdown = ""
    st.session_state.update(
        query=query, research=research, leads=leads, emails={},
        usage={**research.usage, "llm_calls": llm.calls, "llm_tokens": llm.total_tokens})
    saved = False
    try:
        get_history().save_run(st.session_state["session_id"], query, leads, research.researched_at)
        saved = True
    except sqlite3.Error as exc:
        logger.error("history save failed: %s", type(exc).__name__)
        st.warning("The results could not be saved to the local history.")
    st.session_state["history_saved"] = saved
    bar.empty()
    return True


# ----------------------------------------------------------------------------
# Pages
# ----------------------------------------------------------------------------
def page_dashboard() -> None:
    runs = history_runs()
    query = st.session_state["query"]
    research = st.session_state["research"]
    leads: list[AnalyzedLead] = st.session_state["leads"]
    usage = st.session_state["usage"]
    df = results_dataframe() if leads else None
    has = df is not None and not df.empty
    buyers = [l for l in leads if l.analysis and l.analysis.company_role not in SUPPLIER_ROLES]
    top_lead = buyers[0] if buyers else (leads[0] if leads else None)

    # ---- top bar
    t_back, t_pills, t_card = st.columns([1, 4.4, 3])
    t_back.button("← New search", on_click=go_to, args=("Find Buyers",), key="d_back")
    if has:
        items = [query.product_name, fmt_time(research.researched_at), query.country,
                 ", ".join(query.buyer_types)]
    else:
        items = ["Type product", "Date range", "Destination country", "Choose buyer types"]
    t_pills.markdown("".join(pill(p, muted=not has) for p in items), unsafe_allow_html=True)
    
    with t_card, st.container(border=True):
        k1, k2 = st.columns([3, 1])
        with k1:
            st.text(query.product_name if has else "ExportMate AI")
            st.caption("Buyer finder")
        with k2:
            st.markdown(render_olostep_logo(48, "dash"), unsafe_allow_html=True)

    # ---- upper block
    up_left, up_right = st.columns([3, 2])
    with up_left:
        c1, c2 = st.columns([2.3, 1])
        with c1, st.container(border=True, height=215):
            if top_lead is None:
                st.text("No research has been run yet.")
                st.caption("This dashboard never shows demo data.")
            else:
                cand, a = top_lead.company.candidate, top_lead.analysis
                st.markdown(f"**{md_escape(cand.display_name)}**")
                google = f"https://www.google.com/search?q={quote_plus(cand.domain)}"
                maps = ("https://www.google.com/maps/search/?api=1&query="
                        + quote_plus(f"{cand.display_name} {query.country}"))
                st.markdown(f"[🔎 Search in Google]({google}) &nbsp;|&nbsp; [📍 Maps]({maps})")
                if st.session_state["history_saved"]:
                    st.markdown('<span class="em-saved">✓ Saved to history</span>', unsafe_allow_html=True)
                label = "Top potential buyer (unconfirmed)" if buyers else "Highest-scored company"
                st.caption(f"{label} | score {a.score if a else '-'} | role: {a.company_role if a else 'unclear'}")
                st.text(cand.homepage)
        with c2, st.container(border=True, height=215):
            n_rel = sum(1 for l in leads if l.analysis and l.analysis.match_category in RELEVANT)
            st.metric("Companies researched", len(df) if has else 0)
            st.metric("Relevant potential leads", n_rel)

        totals = country_totals(runs, query, df)
        with st.container(border=True, height=430):
            m1, m2 = st.columns([1.7, 1])
            with m1:
                if totals:
                    draw_map(totals)
                else:
                    st.caption("The map fills in after the first research run.")
            with m2:
                st.markdown("**Major researched countries:**")
                with st.container(height=330, border=False):
                    grand = sum(totals.values()) or 1
                    for name, count in sorted(totals.items(), key=lambda kv: -kv[1]):
                        share = count / grand
                        st.text(f"{flag(name)} {name}   {share * 100:.1f}%")
                        st.progress(share)
                    if not totals:
                        st.caption("No countries yet.")

    with up_right, st.container(border=True, height=660):
        counter, names = product_counts(df) if has else (Counter(), {})
        h1, h2 = st.columns([1, 1.4])
        h1.markdown(f"**{len(counter)} Products**")
        h2.button("See all results details ↗", on_click=go_to, args=("Buyer Research Results",),
                  key="d_see_results", disabled=not has)
        if counter:
            draw_product_pie(counter, names)
            st.caption("Products seen on the researched websites (number of companies offering each).")
        else:
            st.caption("Appears after the first research run.")
        if has:
            by_cat = df["Match Category"].value_counts()
            st.caption(" | ".join(f"{c}: {int(by_cat.get(c, 0))}" for c in CATEGORIES))
            st.caption(f"Olostep: {usage.get('search_calls', 0)} search(es), {usage.get('scrape_calls', 0)} "
                       f"page scrape(s), {usage.get('search_credits', 0)} search credits | "
                       f"AI: {usage.get('llm_calls', 0)} call(s), {usage.get('llm_tokens', 0)} tokens")

    # ---- lower block
    lo_left, lo_right = st.columns([3, 2])
    with lo_left, st.container(border=True, height=440):
        h1, h2 = st.columns([1, 1.4])
        h1.markdown(f"**{len(df) if has else 0} Companies researched**")
        h2.button("See all results details ↗", on_click=go_to, args=("Buyer Research Results",),
                  key="d_see_results2", disabled=not has)
        if has:
            table = pd.DataFrame({
                "Date": df["Researched At"].str[:10],
                "Product description": df["Products"],
                "Score": df["Relevance Score"],
                "Category": df["Match Category"],
                "Company": df["Company"],
                "Website": df["Website"],
            })
            st.dataframe(table, hide_index=True, height=340, column_config={
                "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
                "Website": st.column_config.LinkColumn("Website")})
        else:
            st.caption("Appears after the first research run.")

    with lo_right, st.container(border=True, height=440):
        h1, h2 = st.columns([1, 1.4])
        h1.markdown(f"**{len(buyers)} Potential buyers**")
        h2.button("See all buyers details ↗", on_click=go_to, args=("Buyer Details",),
                  key="d_see_buyers", disabled=not has)
        with st.container(height=340, border=False):
            if not has:
                st.caption("Appears after the first research run.")
            elif not buyers:
                st.caption("No buyer-type companies were found in the last research.")
            for lead in buyers:
                a, cand = lead.analysis, lead.company.candidate
                icon = flag(query.country) if a.located_in_target_country == "yes" else "🌐"
                r1, r2 = st.columns([3, 1])
                r1.text(f"{icon} {cand.display_name}")
                r2.text(f"{a.score}%")
                st.progress(min(max(a.score, 0), 100) / 100)
                st.caption(f"{a.match_category} | in target country: {a.located_in_target_country}")
            hidden = len(leads) - len(buyers)
            if has and hidden:
                st.caption(f"{hidden} company(ies) hidden: they look like suppliers or marketplaces.")
    st.caption(DISCLAIMER)


def page_find_buyers() -> None:
    st.header("Find Buyers")
    missing = settings.missing_keys()
    if missing:
        st.error("Missing configuration in .env: " + ", ".join(missing))
    st.caption(
        f"Each buyer type starts one Olostep search (about 15 credits per search in our tests). "
        f"One run is limited to {settings.max_search_queries} searches and "
        f"{settings.max_scrapes_per_run} page scrapes.")

    cap = max(1, min(20, settings.max_leads_per_run, settings.max_scrapes_per_run))
    with st.form("find_buyers_form"):
        product_name = st.text_input("Product name *", placeholder="Cotton T-shirts", max_chars=100)
        product_description = st.text_area("Product description (optional)", max_chars=500, height=80)
        col1, col2 = st.columns(2)
        country_choice = col1.selectbox("Target country *", COUNTRIES)
        country_other = col2.text_input("Other country (optional, overrides the list)", max_chars=60)
        buyer_types = st.multiselect("Buyer types *", ALLOWED_BUYER_TYPES,
                                     default=["Wholesalers", "Distributors"])
        product_category = st.text_input("Product category (optional)", placeholder="Apparel", max_chars=80)
        business_description = st.text_area(
            "Your business description *", max_chars=600, height=100,
            placeholder="Pakistani cotton T-shirt manufacturer based in Lahore.")
        max_leads = 1 if cap == 1 else st.slider("Maximum companies to research", 1, cap, min(5, cap))
        submitted = st.form_submit_button("Search for buyers", type="primary", disabled=bool(missing))

    if not submitted:
        return
    try:
        query = ExportQuery(
            product_name=product_name, product_description=product_description,
            country=country_other.strip() or country_choice, buyer_types=buyer_types,
            business_description=business_description, product_category=product_category,
            max_leads=max_leads)
    except ValidationError as exc:
        for err in exc.errors():
            st.error(f"{' > '.join(str(p) for p in err['loc'])}: {err['msg']}")
        return
    if run_research(query):
        go_to("Dashboard")
        st.rerun()


def page_results() -> None:
    st.header("Buyer Research Results")
    research = st.session_state["research"]
    if research is None:
        st.info("No research yet. Use **Find Buyers** first.")
        return
    st.text(f"Last research: {fmt_time(research.researched_at)}")
    for warning in research.warnings:
        st.warning(warning)
    if not st.session_state["leads"]:
        st.info("No companies were found for this search.")
        return

    df = results_dataframe()
    f1, f2, f3 = st.columns([2, 2, 1])
    chosen = f1.multiselect("Match category", CATEGORIES, default=CATEGORIES)
    text = f2.text_input("Search company or product", max_chars=100)
    min_score = f3.number_input("Minimum score", min_value=0, max_value=100, value=0)

    mask = df["Match Category"].isin(chosen) & (df["Relevance Score"] >= min_score)
    if text.strip():
        t = text.strip()
        mask &= (df["Company"].str.contains(t, case=False, regex=False)
                 | df["Domain"].str.contains(t, case=False, regex=False)
                 | df["Products"].str.contains(t, case=False, regex=False))
    view = df[mask]
    if view.empty:
        st.info("No companies match the filters.")
        return

    st.dataframe(
        view[["Company", "Domain", "Relevance Score", "Match Category", "Company Role",
              "Public Emails", "Public Phones", "Website", "Verification Status"]],
        hide_index=True, column_config={"Website": st.column_config.LinkColumn("Website")})
    st.caption("Company names are derived from website domains, not verified legal names. "
               "Open **Buyer Details** for the evidence and sources behind each score.")
    st.download_button("Download CSV (filtered rows)", data=to_csv_bytes(view),
                       file_name="exportmate_leads.csv", mime="text/csv")
    st.caption(DISCLAIMER)


def page_details() -> None:
    st.header("Buyer Details")
    leads: list[AnalyzedLead] = st.session_state["leads"]
    if not leads:
        st.info("No research results yet.")
        return
    labels = {l.company.candidate.domain: lead_label(l) for l in leads}
    domain = st.selectbox("Company", list(labels), format_func=labels.get)
    lead = next(l for l in leads if l.company.candidate.domain == domain)
    company, cand, a = lead.company, lead.company.candidate, lead.analysis

    st.subheader(cand.display_name)
    st.caption("Name derived from the website domain, not a verified legal name.")
    link1, link2 = st.columns(2)
    link1.link_button("Open website", cand.homepage)
    link2.link_button("Open researched page", company.page.url)
    if company.injection_flags:
        st.warning("Instruction-like text was found on this website. It was flagged and ignored "
                   "by the agent, but treat the site with caution.")

    st.markdown("#### Website facts (from public pages)")
    st.text(f"Verification status: {company.verification_status}")
    st.text("Public emails: " + (", ".join(company.contacts.emails) or "Not Found"))
    st.text("Public phones: " + (", ".join(company.contacts.phones) or "Not Found"))
    st.text(f"Contact details found on: {company.contacts.source_url or 'Not Found'}")
    if company.contacts.contact_page_url:
        st.link_button("Open contact page", company.contacts.contact_page_url)
    st.text(f"Last researched: {fmt_time(st.session_state['research'].researched_at)}")

    st.markdown("#### AI interpretation (an estimate, not a verified fact)")
    if a is None:
        st.error(lead.error or "This company could not be analysed.")
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Relevance score", f"{a.score}/100")
    m2.metric("Match category", a.match_category)
    m3.metric("Confidence", a.confidence)
    st.text(f"Status: {a.status}")
    st.text(f"Company role: {a.company_role} | In target country: {a.located_in_target_country}")
    st.text(f"Business category: {a.business_category or 'Not Found'}")
    st.text("Products seen: " + (", ".join(a.products_found) or "Not Found"))
    if a.criteria:
        st.dataframe(pd.DataFrame([a.criteria]), hide_index=True)
        st.caption("Maximum points: product 40, buyer type 25, country 20, evidence 15. "
                   "The total is added up by the app, not by the AI.")
    st.text("Explanation: " + a.explanation)

    st.markdown("#### Supporting evidence")
    if not a.evidence:
        st.info("No usable evidence was returned for this company.")
    for i, e in enumerate(a.evidence, 1):
        with st.container(border=True):
            st.text("VERIFIED: quote found in the page text" if e.quote_verified
                    else "UNVERIFIED: quote not found in the page text")
            st.text(f"AI interpretation: {e.statement}")
            if e.quote:
                st.text(f'Page text: "{e.quote}"')
            st.link_button(f"Open source {i}", e.source_url)
    if a.missing_information:
        st.markdown("#### Missing information")
        for item in a.missing_information:
            st.text(f"- {item}")
    for note in a.notes:
        st.info(note)
    st.caption(f"AI-generated analysis ({a.model_name or 'AI model'}). {DISCLAIMER}")


def page_emails() -> None:
    st.header("Email Generator")
    leads: list[AnalyzedLead] = st.session_state["leads"]
    if not leads:
        st.info("No research results yet.")
        return
    st.warning("Drafts are for human review. This app never sends email. Fill in the "
               "[placeholders] and check every statement before sending.")

    eligible = [l for l in leads if not eligibility_problem(l)]
    for lead in leads:
        problem = eligibility_problem(lead)
        if problem:
            st.text(f"No draft for {lead.company.candidate.domain}: {problem}")
    if not eligible:
        st.info("No company is eligible for an email draft.")
        return

    labels = {l.company.candidate.domain: lead_label(l) for l in eligible}
    chosen = st.multiselect("Companies to write to", list(labels), format_func=labels.get,
                            default=list(labels)[:3])
    missing = settings.missing_keys()
    if st.button("Generate email drafts", type="primary", disabled=bool(missing) or not chosen):
        bar = st.progress(0.0, text="Drafting...")
        llm = LLMService()
        try:
            results = generate_emails(
                llm, st.session_state["query"], [l for l in eligible if l.company.candidate.domain in chosen],
                progress=lambda m, f: bar.progress(min(max(f, 0.0), 1.0), text=m[:100]))
            for r in results:
                st.session_state["emails"][r.company_domain] = r
            usage = st.session_state["usage"]
            usage["llm_calls"] = usage.get("llm_calls", 0) + llm.calls
            usage["llm_tokens"] = usage.get("llm_tokens", 0) + llm.total_tokens
        except LLMAuthError:
            st.error("The AI service rejected the API key. Check LLM_API_KEY in your .env file.")
        except LLMError as exc:
            st.error(f"Email drafting stopped: {redact_secrets(exc)}")
        except Exception as exc:
            logger.error("unexpected email error: %s", redact_secrets(repr(exc))[:300])
            st.error("Something went wrong while drafting. Please try again.")
        finally:
            bar.empty()
            llm.close()

    for domain, result in st.session_state["emails"].items():
        with st.expander(f"Draft for {domain}", expanded=True):
            if result.draft is None:
                st.info(result.skipped_reason or "No draft was created.")
                continue
            d = result.draft
            st.code(d.full_text(), language=None)
            st.text("Suggested recipient (from the website): "
                    + (", ".join(d.suggested_recipients) or "Not Found, use the contact page"))
            st.text("Facts came from: " + " | ".join(d.source_urls))
            st.download_button("Download draft (.txt)", data=d.full_text(),
                               file_name=f"draft_{domain}.txt", mime="text/plain", key=f"dl_{domain}")


def page_history() -> None:
    st.header("Research History")
    st.caption("History is stored locally in data/history.db for this browser session. "
               "Only summaries are saved: no page text, quotes or email drafts.")
    store, sid = get_history(), st.session_state["session_id"]
    runs = history_runs()
    if not runs:
        st.info("No saved research for this session yet.")
    else:
        st.dataframe(pd.DataFrame(runs).rename(columns={
            "id": "Run", "created_at": "Researched at", "product": "Product", "country": "Country",
            "buyer_types": "Buyer types", "n_companies": "Companies", "n_relevant": "Relevant"}),
            hide_index=True)
        labels = {r["id"]: f"Run {r['id']}: {r['product']} in {r['country']} ({r['created_at']})" for r in runs}
        run_id = st.selectbox("Open a past run", list(labels), format_func=labels.get)
        try:
            rows = store.get_leads(sid, run_id)
        except sqlite3.Error:
            rows = []
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True,
                         column_config={"website": st.column_config.LinkColumn("website")})

    st.divider()
    st.subheader("Clear data")
    confirm = st.checkbox("I understand this deletes the saved history of this session.")
    if st.button("Clear research history", disabled=not confirm):
        try:
            st.success(f"Deleted {store.clear(sid)} saved run(s).")
        except sqlite3.Error:
            st.error("The history could not be cleared.")
    if st.button("Clear current results from this session"):
        st.session_state.update(query=None, research=None, leads=[], emails={}, usage={},
                                history_saved=False)
        st.success("Current results cleared.")


def page_security() -> None:
    st.header("Security & Privacy")
    st.markdown("""
#### What the app does
- **API keys** live in `.env` (never in code or Git), are never shown, logged or sent to the AI.
- **Prompt injection:** website text is wrapped in random untrusted markers; the AI has no tools; its answers must pass strict JSON validation; website text only ever flags content, it never gives orders.
- **SSRF:** only public http/https URLs are accepted (private, loopback, link-local and cloud-metadata addresses are blocked, DNS results are checked). Olostep, not this server, fetches the websites.
- **Input validation:** length limits, allowed values and type checks on every form field.
- **Credit protection:** limits on searches, scrapes, AI calls and runs per session, plus timeouts, limited retries and backoff.
- **Scores** are added up by the app from AI ratings; quotes are checked against the page text; invented source URLs are discarded.
- **CSV export** neutralises spreadsheet formulas.
- **Privacy:** only public business information is collected; scraped page text is dropped after analysis; history keeps summaries only and can be cleared.

#### Honest limitations
- This app has **not been penetration-tested**. Automated tests cover the main checks but cannot prove it is secure.
- Injection detection by keywords is a heuristic and can be bypassed; the structural defences above matter more.
- The DNS check and the actual fetch (done by Olostep) happen at different moments, so a small DNS-rebinding gap remains.
- AI scores can change between runs for the same company. They estimate relevance and do not confirm that a company imports anything.
- Emails and phone numbers are found by pattern matching and may be missed, outdated or wrong. Verify them on the source page.
- On the free tier of some AI providers, prompts may be used to improve their products. Only public website excerpts are sent.
- History is scoped to the browser session. If this app is deployed for several users, add real authentication.
- The dashboard map downloads world shapes from a public CDN (jsDelivr) in your browser. No research data is sent.
""")
    st.caption(DISCLAIMER)


# ----------------------------------------------------------------------------
# Main Layout
# ----------------------------------------------------------------------------
init_state()
if "goto" in st.session_state:
    st.session_state["page"] = st.session_state.pop("goto")

with st.sidebar:
    # Single-line HTML string to prevent Markdown from treating it as a code block
    logo_svg = render_olostep_logo(52, "side")
    brand_html = f'<div class="em-brand-header"><div class="em-brand-logo">{logo_svg}</div><div class="em-brand-text"><div class="em-brand-name">ExportMate AI</div><div class="em-brand-sub">Powered by Olostep</div></div></div>'
    st.markdown(brand_html, unsafe_allow_html=True)

    # Single-line HTML for Tagline
    tagline_html = '<div class="em-tagline-wrap"><div class="em-tagline-main">Discover Global Buyers.</div><div class="em-tagline-sub">Research Smarter · Export Further</div></div>'
    st.markdown(tagline_html, unsafe_allow_html=True)

    st.divider()

    # ---- Navigation ----
    st.markdown('<div class="em-nav-label">Navigation</div>', unsafe_allow_html=True)
    st.radio("Page", PAGES, key="page", label_visibility="collapsed")

    st.divider()

    # ---- Session Usage ----
    used = st.session_state["run_count"]
    limit = settings.max_session_runs
    st.markdown('<div class="em-runs-label">Session usage</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="em-runs">'
        f'<div class="em-runs-value">{used}<span>/ {limit} runs</span></div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.progress(min(used / limit, 1.0) if limit else 0.0)

    missing_keys = settings.missing_keys()
    if missing_keys:
        st.error("Missing configuration: " + ", ".join(missing_keys))

    # ---- Disclaimer ----
    st.markdown(
        f'<div class="em-disclaimer">{html.escape(DISCLAIMER)}</div>',
        unsafe_allow_html=True,
    )

{
    "Dashboard": page_dashboard,
    "Find Buyers": page_find_buyers,
    "Buyer Research Results": page_results,
    "Buyer Details": page_details,
    "Email Generator": page_emails,
    "Research History": page_history,
    "Security & Privacy": page_security,
}[st.session_state["page"]]()