"""Schemas for AI buyer analysis.

RawAnalysis   = what we accept from the LLM (strictly validated, untrusted).
BuyerAnalysis = what the app stores and shows (the score is computed by OUR code).
"""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MatchCategory = Literal["Highly Relevant", "Potentially Relevant", "Weak Match", "Insufficient Evidence"]
CompanyRole = Literal["buyer", "supplier_or_manufacturer", "marketplace_or_directory", "unclear"]
Presence = Literal["yes", "no", "unclear"]
Confidence = Literal["High", "Medium", "Low"]


def _short(value: Any, limit: int) -> str:
    """Collapse whitespace and cap length (never raises)."""
    return " ".join(str(value if value is not None else "").split())[:limit]


def _short_list(value: Any, item_limit: int, max_items: int) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("expected a list")
    return [s for s in (_short(v, item_limit) for v in value[:max_items]) if s]


class RawEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")
    statement: str = Field(min_length=1, max_length=200)
    quote: str = Field(default="", max_length=200)
    source_url: str = Field(min_length=1, max_length=2048)

    @field_validator("statement", "quote", mode="before")
    @classmethod
    def _trim_text(cls, v: Any) -> str:
        return _short(v, 200)

    @field_validator("source_url", mode="before")
    @classmethod
    def _trim_url(cls, v: Any) -> str:
        return _short(v, 2048)


class RawAnalysis(BaseModel):
    """Exactly what we ask the LLM for. Unknown fields (like a fake 'score') are ignored."""
    model_config = ConfigDict(extra="ignore")

    product_match: int = Field(ge=0, le=40)
    buyer_type_match: int = Field(ge=0, le=25)
    country_relevance: int = Field(ge=0, le=20)
    evidence_quality: int = Field(ge=0, le=15)
    company_role: CompanyRole
    located_in_target_country: Presence
    business_category: str = Field(default="", max_length=100)
    products_found: list[str] = Field(default_factory=list)
    explanation: str = Field(min_length=1, max_length=700)
    evidence: list[RawEvidence] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    confidence: Confidence

    @field_validator("company_role", "located_in_target_country", mode="before")
    @classmethod
    def _lower(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("confidence", mode="before")
    @classmethod
    def _capitalize(cls, v: Any) -> Any:
        return v.strip().capitalize() if isinstance(v, str) else v

    @field_validator("business_category", mode="before")
    @classmethod
    def _trim_category(cls, v: Any) -> str:
        return _short(v, 100)

    @field_validator("explanation", mode="before")
    @classmethod
    def _trim_explanation(cls, v: Any) -> str:
        return _short(v, 700)

    @field_validator("products_found", mode="before")
    @classmethod
    def _trim_products(cls, v: Any) -> list[str]:
        return _short_list(v, 80, 8)

    @field_validator("missing_information", mode="before")
    @classmethod
    def _trim_missing(cls, v: Any) -> list[str]:
        return _short_list(v, 120, 6)

    @field_validator("evidence", mode="before")
    @classmethod
    def _limit_evidence(cls, v: Any) -> list:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("expected a list")
        return v[:5]


class Evidence(BaseModel):
    statement: str          # AI interpretation
    quote: str              # text the AI says it copied from the page
    source_url: str         # one of the URLs we actually researched
    quote_verified: bool    # True only if our code found the quote in the page text


class BuyerAnalysis(BaseModel):
    score: int = Field(ge=0, le=100)                    # computed by our code, not the LLM
    criteria: dict[str, int] = Field(default_factory=dict)
    match_category: MatchCategory
    status: str                                         # never says "confirmed buyer"
    company_role: CompanyRole = "unclear"
    located_in_target_country: Presence = "unclear"
    business_category: str = ""
    products_found: list[str] = Field(default_factory=list)
    explanation: str = ""
    evidence: list[Evidence] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    confidence: Confidence = "Low"
    notes: list[str] = Field(default_factory=list)      # why the score/category was adjusted
    ai_generated: bool = True
    model_name: str = ""