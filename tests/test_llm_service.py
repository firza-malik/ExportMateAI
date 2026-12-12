import httpx
import pytest

from config import Settings
from services.llm_service import (
    LLMAuthError, LLMBudgetError, LLMError, LLMInvalidOutputError, LLMService,
)

FAKE_KEY = "llm-key-SECRET-98765"
URL = "https://llm.example.com/v1/chat/completions"


def make_llm(handler, max_calls: int = 40, **settings_overrides) -> LLMService:
    cfg = Settings(**{"llm_api_key": FAKE_KEY, "llm_base_url": "https://llm.example.com/v1/",
                      "llm_model": "test-model", "llm_max_tokens": 500, **settings_overrides})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return LLMService(config=cfg, client=client, max_calls=max_calls, sleep=lambda s: None)


def ok(content: str, finish: str = "stop") -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"finish_reason": finish, "message": {"role": "assistant", "content": content}}],
        "usage": {"total_tokens": 12},
    })


def test_plain_json_and_request_shape():
    def handler(request):
        assert str(request.url) == URL
        assert request.headers["Authorization"] == f"Bearer {FAKE_KEY}"
        body = request.content.decode()
        assert FAKE_KEY not in body                 # the key never goes into the prompt/body
        assert '"model":"test-model"' in body.replace(" ", "")
        return ok('{"a": 1}')
    llm = make_llm(handler)
    assert llm.complete_json("sys", "user") == {"a": 1}
    assert llm.total_tokens == 12


def test_code_fences_are_stripped():
    assert make_llm(lambda r: ok('```json\n{"a": 2}\n```')).complete_json("s", "u") == {"a": 2}


def test_json_inside_extra_prose_is_extracted():
    assert make_llm(lambda r: ok('Sure! {"a": 3} Hope that helps.')).complete_json("s", "u") == {"a": 3}


def test_non_json_answer_is_rejected():
    with pytest.raises(LLMInvalidOutputError):
        make_llm(lambda r: ok("I cannot help with that.")).complete_json("s", "u")


def test_empty_answer_is_rejected():
    with pytest.raises(LLMInvalidOutputError):
        make_llm(lambda r: ok("   ")).complete_json("s", "u")


def test_truncated_answer_gives_clear_error():
    with pytest.raises(LLMError, match="cut off"):
        make_llm(lambda r: ok('{"a":', finish="length")).complete_json("s", "u")


def test_retry_on_429_then_success():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        return httpx.Response(429) if calls["n"] == 1 else ok('{"a": 1}')
    assert make_llm(handler).complete_json("s", "u") == {"a": 1}
    assert calls["n"] == 2


def test_rate_limit_gives_up_after_limited_retries():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        return httpx.Response(429)
    llm = make_llm(handler)
    with pytest.raises(LLMError):
        llm.complete_json("s", "u")
    assert calls["n"] == 3 and llm.calls == 3


def test_auth_error_not_retried_and_leaks_no_key():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        return httpx.Response(401, json={"error": {"message": f"bad key {FAKE_KEY}"}})
    with pytest.raises(LLMAuthError) as exc:
        make_llm(handler).complete_json("s", "u")
    assert calls["n"] == 1 and FAKE_KEY not in str(exc.value)


def test_error_body_shaped_as_list_is_handled_and_redacted():
    body = [{"error": {"code": 404, "message": f"model is gone {FAKE_KEY}"}}]
    with pytest.raises(LLMError) as exc:
        make_llm(lambda r: httpx.Response(404, json=body)).complete_json("s", "u")
    assert "model is gone" in str(exc.value)
    assert FAKE_KEY not in str(exc.value)


def test_timeout_is_handled_safely():
    def handler(request):
        raise httpx.ReadTimeout("slow")
    with pytest.raises(LLMError) as exc:
        make_llm(handler).complete_json("s", "u")
    assert FAKE_KEY not in str(exc.value)


def test_call_budget_enforced():
    llm = make_llm(lambda r: ok('{"a": 1}'), max_calls=1)
    llm.complete_json("s", "u")
    with pytest.raises(LLMBudgetError):
        llm.complete_json("s", "u")


def test_missing_configuration_is_reported():
    with pytest.raises(LLMError, match="not configured"):
        make_llm(lambda r: ok("{}"), llm_api_key="").complete_json("s", "u")


def test_plain_http_base_url_rejected():
    with pytest.raises(LLMError, match="https"):
        make_llm(lambda r: ok("{}"), llm_base_url="http://llm.example.com/v1").complete_json("s", "u")