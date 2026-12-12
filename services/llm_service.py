"""LLM client (OpenAI-compatible chat completions). Provider is set in .env.

Verified for Gemini: POST {LLM_BASE_URL}/chat/completions with a Bearer key.
The LLM gets NO tools. Its reply is treated as untrusted text and must parse
as a JSON object before anything else looks at it.
"""
import json
import logging
import re
import time
from typing import Callable

import httpx

from config import Settings, settings as default_settings
from services.security_service import redact_secrets

logger = logging.getLogger("exportmate.llm")

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRIES = 2            # total attempts = 1 + MAX_RETRIES
BACKOFF_SECONDS = 2.0      # waits 2s, then 4s


class LLMError(Exception):
    """Safe, user-presentable LLM failure (never contains secrets)."""


class LLMAuthError(LLMError):
    """API key rejected. Retrying will not help."""


class LLMBudgetError(LLMError):
    """The per-run call limit was reached (free-tier protection)."""


class LLMInvalidOutputError(LLMError):
    """The model answered, but not with a usable JSON object."""


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def parse_json_object(text: str) -> dict:
    """Parse a JSON object from model text (tolerates code fences and extra prose)."""
    s = _FENCE.sub("", text.strip()).strip()
    candidates = [s]
    start, end = s.find("{"), s.rfind("}")
    if 0 <= start < end:
        candidates.append(s[start:end + 1])
    for candidate in candidates:
        try:
            obj = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    raise LLMInvalidOutputError("The AI answer was not a valid JSON object.")


class LLMService:
    def __init__(
        self,
        config: Settings = default_settings,
        client: httpx.Client | None = None,
        max_calls: int = 40,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._max_calls = max_calls
        self._sleep = sleep
        # follow_redirects=False: we only talk to one fixed API host.
        self._client = client or httpx.Client(timeout=config.request_timeout, follow_redirects=False)
        self.calls = 0
        self.total_tokens = 0

    @property
    def model(self) -> str:
        return self._config.llm_model

    # ------------------------------------------------------------------ helpers
    def _clean(self, text: object) -> str:
        return redact_secrets(text, extra_secrets=(self._config.llm_api_key,))

    def _ready(self) -> None:
        c = self._config
        if not (c.llm_api_key and c.llm_base_url and c.llm_model):
            raise LLMError("The AI model is not configured (check LLM_API_KEY, LLM_BASE_URL, LLM_MODEL).")
        if not c.llm_base_url.lower().startswith("https://"):
            raise LLMError("LLM_BASE_URL must start with https://")

    def _api_message(self, resp: httpx.Response) -> str:
        """Short, redacted error text from the provider (handles dict and list bodies)."""
        try:
            body = resp.json()
            if isinstance(body, list) and body:
                body = body[0]
            err = body.get("error") if isinstance(body, dict) else None
            msg = err.get("message") if isinstance(err, dict) else err
            return self._clean(str(msg or ""))[:200]
        except Exception:
            return ""

    def _parse(self, resp: httpx.Response) -> dict:
        try:
            data = resp.json()
        except ValueError:
            raise LLMError("The AI service returned a non-JSON response.")
        if isinstance(data, list) and data:
            data = data[0]
        if not isinstance(data, dict):
            raise LLMError("The AI service returned an unexpected response shape.")

        usage = data.get("usage")
        if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), int):
            self.total_tokens += usage["total_tokens"]

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise LLMError("The AI response did not contain any choices.")
        first = choices[0]
        if first.get("finish_reason") == "length":
            raise LLMError("The AI answer was cut off (raise LLM_MAX_TOKENS in .env).")
        message = first.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LLMInvalidOutputError("The AI returned an empty answer.")
        return parse_json_object(content)

    # --------------------------------------------------------------- public API
    def complete_json(self, system: str, user: str) -> dict:
        """Send one prompt and return the model's answer as a dict (untrusted!)."""
        self._ready()
        url = self._config.llm_base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self._config.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": self._config.llm_max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self._config.llm_api_key}",
            "Content-Type": "application/json",
        }

        last_problem = "unknown error"
        for attempt in range(MAX_RETRIES + 1):
            if self.calls >= self._max_calls:
                raise LLMBudgetError("The AI call limit for this run was reached.")
            self.calls += 1
            try:
                resp = self._client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException:
                last_problem = "timeout"
            except httpx.TransportError:
                last_problem = "network error"
            else:
                status = resp.status_code
                if 200 <= status < 300:
                    return self._parse(resp)
                if status in (401, 403):
                    raise LLMAuthError(f"The AI service rejected the API key (HTTP {status}).")
                if status in RETRY_STATUSES:
                    last_problem = f"HTTP {status}"
                else:
                    raise LLMError(f"The AI service returned HTTP {status}: {self._api_message(resp)}")

            if attempt < MAX_RETRIES:
                wait = BACKOFF_SECONDS * (2 ** attempt)
                logger.warning("llm call failed (%s); retrying in %.1fs", last_problem, wait)
                self._sleep(wait)

        raise LLMError(f"The AI service failed after retries ({last_problem}).")

    def close(self) -> None:
        self._client.close()