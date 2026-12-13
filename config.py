"""Central configuration. Loads settings from environment variables or Streamlit secrets.

Secrets are never printed or logged from this module.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Always load the .env that sits next to this file (local development).
load_dotenv(Path(__file__).resolve().parent / ".env")

# Cloud support: if Streamlit secrets are configured, copy them into os.environ
# so the rest of the code (which reads os.getenv) works without changes.
try:
    import streamlit as st
    if hasattr(st, "secrets"):
        for _key, _value in st.secrets.items():
            if isinstance(_value, (str, int, float, bool)):
                os.environ.setdefault(_key, str(_value))
except Exception:  # noqa: BLE001 - Streamlit not available or no secrets configured
    pass

PLACEHOLDER_MARKERS = ("your_", "_here", "changeme")


def _int(name: str, default: int) -> int:
    """Read an integer env var safely, falling back to a default."""
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _is_real(value: str) -> bool:
    """True only if the value is non-empty and not a placeholder."""
    v = value.strip().lower()
    return bool(v) and not any(m in v for m in PLACEHOLDER_MARKERS)


@dataclass(frozen=True)
class Settings:
    olostep_api_key: str = field(default_factory=lambda: os.getenv("OLOSTEP_API_KEY", "").strip(), repr=False)
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", "").strip(), repr=False)
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "qwen"))
    llm_base_url: str = field(default_factory=lambda: os.getenv("LLM_BASE_URL", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", ""))

    max_leads_per_run: int = field(default_factory=lambda: _int("MAX_LEADS_PER_RUN", 10))
    max_search_queries: int = field(default_factory=lambda: _int("MAX_SEARCH_QUERIES", 4))
    max_scrapes_per_run: int = field(default_factory=lambda: _int("MAX_SCRAPES_PER_RUN", 10))
    max_session_runs: int = field(default_factory=lambda: _int("MAX_SESSION_RUNS", 5))
    request_timeout: int = field(default_factory=lambda: _int("REQUEST_TIMEOUT_SECONDS", 30))
    llm_max_tokens: int = field(default_factory=lambda: _int("LLM_MAX_TOKENS", 1000))

    def missing_keys(self) -> list[str]:
        """Return NAMES of missing or placeholder settings (never their values)."""
        missing = []
        if not _is_real(self.olostep_api_key):
            missing.append("OLOSTEP_API_KEY")
        if not _is_real(self.llm_api_key):
            missing.append("LLM_API_KEY")
        return missing


settings = Settings()