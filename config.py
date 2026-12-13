
"""
Central configuration for ExportMate AI.

Loads settings from:
1. Local .env file
2. Streamlit Cloud Secrets
3. Environment variables

API keys are never printed or logged.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


# --------------------------------------------------
# 1. Load local .env file
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env", override=False)


# --------------------------------------------------
# 2. Load Streamlit Cloud Secrets
# --------------------------------------------------

try:
    import streamlit as st

    for key in (
        "OLOSTEP_API_KEY",
        "LLM_API_KEY",
        "LLM_PROVIDER",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "MAX_LEADS_PER_RUN",
        "MAX_SEARCH_QUERIES",
        "MAX_SCRAPES_PER_RUN",
        "MAX_SESSION_RUNS",
        "REQUEST_TIMEOUT_SECONDS",
        "LLM_MAX_TOKENS",
    ):
        try:
            value = st.secrets.get(key)

            if value is not None and str(value).strip():
                os.environ[key] = str(value).strip()

        except Exception:
            continue

except Exception:
    # Streamlit may not be available during local imports.
    pass


# --------------------------------------------------
# 3. Configuration helpers
# --------------------------------------------------

PLACEHOLDER_MARKERS = (
    "your_",
    "_here",
    "changeme",
    "paste_your",
)


def _int(name: str, default: int) -> int:
    """Read an integer environment variable safely."""

    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _is_real(value: str) -> bool:
    """Check whether a configuration value is valid."""

    if not value:
        return False

    value = value.strip().lower()

    return bool(value) and not any(
        marker in value for marker in PLACEHOLDER_MARKERS
    )


# --------------------------------------------------
# 4. Application settings
# --------------------------------------------------

@dataclass(frozen=True)
class Settings:

    # API credentials
    olostep_api_key: str = field(
        default_factory=lambda: os.getenv(
            "OLOSTEP_API_KEY", ""
        ).strip(),
        repr=False,
    )

    llm_api_key: str = field(
        default_factory=lambda: os.getenv(
            "LLM_API_KEY", ""
        ).strip(),
        repr=False,
    )

    # LLM configuration
    llm_provider: str = field(
        default_factory=lambda: os.getenv(
            "LLM_PROVIDER", "qwen"
        ).strip(),
    )

    llm_base_url: str = field(
        default_factory=lambda: os.getenv(
            "LLM_BASE_URL", ""
        ).strip(),
    )

    llm_model: str = field(
        default_factory=lambda: os.getenv(
            "LLM_MODEL", ""
        ).strip(),
    )

    # Lead generation limits
    max_leads_per_run: int = field(
        default_factory=lambda: _int(
            "MAX_LEADS_PER_RUN", 10
        )
    )

    max_search_queries: int = field(
        default_factory=lambda: _int(
            "MAX_SEARCH_QUERIES", 4
        )
    )

    max_scrapes_per_run: int = field(
        default_factory=lambda: _int(
            "MAX_SCRAPES_PER_RUN", 10
        )
    )

    max_session_runs: int = field(
        default_factory=lambda: _int(
            "MAX_SESSION_RUNS", 5
        )
    )

    request_timeout: int = field(
        default_factory=lambda: _int(
            "REQUEST_TIMEOUT_SECONDS", 30
        )
    )

    llm_max_tokens: int = field(
        default_factory=lambda: _int(
            "LLM_MAX_TOKENS", 1000
        )
    )

    # Validate required API credentials
    def missing_keys(self) -> list[str]:
        """Return names of missing configuration keys."""

        missing = []

        if not _is_real(self.olostep_api_key):
            missing.append("OLOSTEP_API_KEY")

        if not _is_real(self.llm_api_key):
            missing.append("LLM_API_KEY")

        return missing


# --------------------------------------------------
# 5. Initialize settings
# --------------------------------------------------

settings = Settings()
