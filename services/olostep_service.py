"""Olostep API client (Search + Scrape) with security and credit protection.

Only documented endpoints and fields confirmed by our real test run are used:
  POST /v1/searches -> top-level credits_consumed, result.links[{url,title,description}]
  POST /v1/scrapes  -> result.markdown_content
"""
import logging
import time
from typing import Callable

import httpx

from config import Settings, settings as default_settings
from models.schemas import MAX_PAGE_CHARS, ScrapedPage, SearchHit
from services.security_service import (
    UnsafeURLError, redact_secrets, sanitize_untrusted_text, validate_public_url,
)

logger = logging.getLogger("exportmate.olostep")

BASE_URL = "https://api.olostep.com"
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRIES = 2          # total attempts = 1 + MAX_RETRIES
BACKOFF_SECONDS = 1.0    # waits 1s, then 2s


class OlostepError(Exception):
    """Safe, user-presentable Olostep failure (never contains secrets)."""


class OlostepAuthError(OlostepError):
    """API key rejected. Retrying will not help."""


class BudgetExceededError(OlostepError):
    """The per-run call limit was reached (credit protection)."""


class OlostepService:
    def __init__(
        self,
        config: Settings = default_settings,
        client: httpx.Client | None = None,
        api_key: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._api_key = api_key if api_key is not None else config.olostep_api_key
        self._sleep = sleep
        # follow_redirects=False: we only talk to one fixed, trusted API host.
        self._client = client or httpx.Client(
            base_url=BASE_URL,
            timeout=config.request_timeout,
            follow_redirects=False,
        )
        self.search_calls = 0
        self.scrape_calls = 0
        self.search_credits = 0  # from Olostep's reported credits_consumed

    # ------------------------------------------------------------------ helpers
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json"}

    def _post(self, path: str, payload: dict) -> dict:
        """POST with timeout handling, limited retries, and exponential backoff."""
        if not self._api_key:
            raise OlostepAuthError("Olostep API key is not configured.")

        last_problem = "unknown error"
        for attempt in range(MAX_RETRIES + 1):
            try:
                resp = self._client.post(path, json=payload, headers=self._headers())
            except httpx.TimeoutException:
                last_problem = "timeout"
            except httpx.TransportError:
                last_problem = "network error"
            else:
                status = resp.status_code
                if 200 <= status < 300:
                    try:
                        data = resp.json()
                    except ValueError:
                        raise OlostepError("Olostep returned an invalid (non-JSON) response.")
                    if not isinstance(data, dict):
                        raise OlostepError("Olostep returned an unexpected response shape.")
                    return data
                if status in (401, 403):
                    raise OlostepAuthError("Olostep rejected the API key (HTTP %d)." % status)
                if status in RETRY_STATUSES:
                    last_problem = f"HTTP {status}"
                else:
                    raise OlostepError(f"Olostep returned HTTP {status}.")

            if attempt < MAX_RETRIES:
                wait = BACKOFF_SECONDS * (2 ** attempt)
                logger.warning("olostep %s failed (%s); retrying in %.1fs", path, last_problem, wait)
                self._sleep(wait)

        raise OlostepError(redact_secrets(f"Olostep request failed after retries ({last_problem})."))

    # --------------------------------------------------------------- public API
    def search(self, query: str) -> list[SearchHit]:
        """Run one Olostep search. Unsafe or malformed links are dropped."""
        if self.search_calls >= self._config.max_search_queries:
            raise BudgetExceededError("Search limit for this run reached.")
        query = sanitize_untrusted_text(query, max_chars=200).strip()
        if len(query) < 3:
            raise OlostepError("Search query is too short.")

        self.search_calls += 1
        data = self._post("/v1/searches", {"query": query})

        try:
            self.search_credits += int(data.get("credits_consumed") or 0)
        except (TypeError, ValueError):
            pass

        links = (data.get("result") or {}).get("links")
        if not isinstance(links, list):
            raise OlostepError("Search response did not contain a list of links.")

        hits: list[SearchHit] = []
        dropped = 0
        for item in links:
            if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                dropped += 1
                continue
            try:
                safe_url = validate_public_url(item["url"])  # SSRF check BEFORE we keep it
            except UnsafeURLError:
                dropped += 1
                continue
            hits.append(SearchHit(
                url=safe_url,
                title=item.get("title") or "",
                description=item.get("description") or "",
                source_query=query,
            ))
        logger.info("search ok: %d hits kept, %d dropped", len(hits), dropped)
        return hits

    def scrape(self, url: str) -> ScrapedPage:
        """Scrape one page as markdown. Returns ok=False (not an exception) for
        page-level problems so one bad site doesn't stop the whole run."""
        try:
            safe_url = validate_public_url(url)
        except UnsafeURLError as exc:
            return ScrapedPage(url=str(url)[:2048], ok=False, error=f"Blocked: {exc}")

        if self.scrape_calls >= self._config.max_scrapes_per_run:
            raise BudgetExceededError("Scrape limit for this run reached.")
        self.scrape_calls += 1

        try:
            data = self._post("/v1/scrapes", {"url_to_scrape": safe_url, "formats": ["markdown"]})
        except OlostepAuthError:
            raise  # fatal for the whole run
        except OlostepError as exc:
            return ScrapedPage(url=safe_url, ok=False, error=str(exc)[:300])

        markdown = (data.get("result") or {}).get("markdown_content")
        if not isinstance(markdown, str) or not markdown.strip():
            return ScrapedPage(url=safe_url, ok=False, error="No page content returned.")
        return ScrapedPage(url=safe_url, ok=True, markdown=sanitize_untrusted_text(markdown, MAX_PAGE_CHARS))

    def usage(self) -> dict[str, int]:
        """Counters for the UI (no secrets)."""
        return {"search_calls": self.search_calls,
                "scrape_calls": self.scrape_calls,
                "search_credits": self.search_credits}

    def close(self) -> None:
        self._client.close()