"""Developer demo: research -> analysis -> ONE email draft (never sent).
Costs: 1 Olostep search + a few scrapes, and ~4 LLM calls. Not part of the app.
"""
from agent.buyer_analyzer import analyze_leads
from agent.email_generator import eligibility_problem, generate_email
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
    leads = analyze_leads(llm, query, research)
    for lead in leads:
        a = lead.analysis
        print(lead.company.candidate.domain, "->", (a.score, a.match_category, a.company_role) if a else lead.error)

    eligible = [l for l in leads if not eligibility_problem(l)]
    if not eligible:
        print("\nNo eligible lead for an email draft.")
    else:
        result = generate_email(llm, query, eligible[0])
        print("\n" + "=" * 70)
        if result.draft:
            d = result.draft
            print("DRAFT FOR HUMAN REVIEW (never sent automatically)\n")
            print(d.full_text())
            print("\nSuggested recipients (from the website):", d.suggested_recipients or "Not Found")
            print("Facts came from:", d.source_urls)
        else:
            print("No draft:", result.skipped_reason)
finally:
    llm.close()
print("\nLLM calls:", llm.calls, "| tokens:", llm.total_tokens)

@pytest.mark.parametrize("claim", [
    " We offer high-quality fabrics.",
    " Our reliable production keeps deadlines.",
    " Our production capabilities are extensive.",
    " We are ISO 9001 certified.",
])
def test_unverifiable_claims_are_rejected(claim):
    llm = FakeLLM([reply(GOOD_BODY + claim)])
    r = generate_email(llm, make_query(), make_lead())
    assert r.draft is None and llm.calls == 2


def test_prompt_forbids_quality_claims():
    assert "no quality claims" in SYSTEM_PROMPT.lower()