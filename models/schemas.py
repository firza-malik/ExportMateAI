"""Pydantic models: input validation + Olostep data containers.

Everything coming from users, search results, or scraped pages is
treated as untrusted, so we validate types, lengths, and characters here.
"""
import re
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field, field_validator

# Control characters (except tab/newline) have no place in our inputs.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_COUNTRY_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,59}$")

ALLOWED_BUYER_TYPES = ["Retailers", "Wholesalers", "Distributors", "Importers"]
# Page text kept for contact extraction. The LLM will get a much smaller excerpt later.
MAX_PAGE_CHARS = 250_000

def _clean_text(value: str) -> str:
    """Reject control characters; collapse leading/trailing whitespace."""
    if _CONTROL_CHARS.search(value):
        raise ValueError("Text contains invalid control characters.")
    return value.strip()


class ExportQuery(BaseModel):
    """What the exporter types into the 'Find Buyers' form."""
    model_config = ConfigDict(str_strip_whitespace=True)

    product_name: str = Field(min_length=2, max_length=100)
    product_description: str = Field(default="", max_length=500)
    country: str = Field(min_length=2, max_length=60)
    buyer_types: list[str] = Field(min_length=1, max_length=4)
    business_description: str = Field(min_length=10, max_length=600)
    product_category: str = Field(default="", max_length=80)
    max_leads: int = Field(default=5, ge=1, le=20)

    @field_validator("product_name", "product_description",
                     "business_description", "product_category")
    @classmethod
    def _no_control_chars(cls, v: str) -> str:
        return _clean_text(v)

    @field_validator("country")
    @classmethod
    def _valid_country(cls, v: str) -> str:
        v = _clean_text(v)
        if not _COUNTRY_RE.match(v):
            raise ValueError("Country may only contain letters, spaces, . ' -")
        return v

    @field_validator("buyer_types")
    @classmethod
    def _valid_buyer_types(cls, v: list[str]) -> list[str]:
        bad = [b for b in v if b not in ALLOWED_BUYER_TYPES]
        if bad:
            raise ValueError(f"Unsupported buyer type(s): {bad}")
        return list(dict.fromkeys(v))  # remove duplicates, keep order


class SearchHit(BaseModel):
    """One link returned by Olostep /v1/searches (result.links[])."""
    url: str = Field(max_length=2048)
    title: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=3000)  # snippet only, not a profile
    source_query: str = Field(default="", max_length=200)

    @field_validator("title", "description", mode="before")
    @classmethod
    def _truncate(cls, v: object) -> str:
        """Search text can be very long, so truncate instead of rejecting."""
        return str(v or "")[:3000]


class ScrapedPage(BaseModel):
    """Result of an Olostep /v1/scrapes call for one website."""
    url: str = Field(max_length=2048)
    ok: bool = False
    markdown: str = ""
    error: str = Field(default="", max_length=300)
    scraped_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("markdown", mode="before")
    @classmethod
    def _cap_size(cls, v: object) -> str:
        """Hard cap on kept page text (the LLM gets a smaller excerpt in Phase 5)."""
        return str(v or "")[:MAX_PAGE_CHARS]