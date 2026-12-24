"""Developer demo: one real end-to-end run (Olostep research + AI analysis).
Costs: 1 search + up to ~3-6 scrapes (Olostep) and ~3 LLM calls. Not part of the app.
"""
from agent.buyer_analyzer import analyze_leads
from agent.lead_finder import find_leads
from models.schemas import ExportQuery
from services.llm_service import LLMService

query = ExportQuery(
    product_name="Cotton T-shirts",
    country="Germany",
    buyer_types=["Wholesalers"],
    business_description="Pakistani cotton T-shirt manufacturer in Lahore.",
    max_leads=3,
)

research = find_leads(query, progress=lambda m, f: print(f"[{f:>4.0%}] {m}"))
llm = LLMService()
try:
    leads = analyze_leads(llm, query, research, progress=lambda m, f: print(f"[AI {f:>4.0%}] {m}"))
finally:
    llm.close()

for lead in leads:
    c = lead.company
    print("\n" + "=" * 70)
    print(c.candidate.display_name, "|", c.candidate.domain)
    print("Emails:", c.contacts.emails or "Not Found", "| Phones:", c.contacts.phones or "Not Found")
    if lead.error:
        print("ERROR:", lead.error)
        continue
    a = lead.analysis
    print(f"Score: {a.score}/100 | {a.match_category} | {a.status}")
    print("Criteria:", a.criteria, "| Confidence:", a.confidence)
    print("Role:", a.company_role, "| In target country:", a.located_in_target_country)
    print("Category:", a.business_category, "| Products:", a.products_found)
    print("Why:", a.explanation)
    for e in a.evidence:
        print("  evidence [", "verified" if e.quote_verified else "UNVERIFIED", "]", e.statement, "->", e.source_url)
    print("Missing:", a.missing_information)
    for n in a.notes:
        print("  note:", n)
print("\nLLM calls:", llm.calls, "| tokens:", llm.total_tokens)