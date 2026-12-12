"""Developer demo: one real, low-cost run of the lead finder (not part of the app)."""
from agent.lead_finder import find_leads
from models.schemas import ExportQuery

query = ExportQuery(
    product_name="Cotton T-shirts",
    country="Germany",
    buyer_types=["Wholesalers"],          # 1 buyer type = 1 search query = fewer credits
    business_description="Pakistani cotton T-shirt manufacturer in Lahore.",
    max_leads=3,
)

result = find_leads(query, progress=lambda msg, frac: print(f"[{frac:>4.0%}] {msg}"))

print("\nQueries:", result.queries)
print("Cleaning:", result.cleaning_stats)
for c in result.companies:
    print("\n---", c.candidate.display_name, "|", c.candidate.domain)
    print("  URL:      ", c.candidate.scrape_url)
    print("  Status:   ", c.verification_status)
    print("  Emails:   ", c.contacts.emails or "Not Found")
    print("  Phones:   ", c.contacts.phones or "Not Found")
    print("  Contact pg:", c.contacts.contact_page_url or "Not Found")
    print("  Found on: ", c.contacts.source_url, "| other addresses ignored:", c.contacts.skipped_emails)
    print("  Flags:    ", c.injection_flags or "none")
    print("\nUsage:", result.usage)
    print("Warnings:", result.warnings or "none")