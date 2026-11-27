"""Проверка клиента Gemini на подменённом HTTP (без сети)."""

import pytest

from validator import llm


class FakeResp:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


def test_retries_on_429_then_parses_json(monkeypatch):
    calls = []
    ok = {"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]}

    def fake_post(url, headers, json, timeout):
        calls.append((url, headers))
        return FakeResp(429, {}) if len(calls) == 1 else FakeResp(200, ok)

    monkeypatch.setattr(llm.requests, "post", fake_post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    client = llm.GeminiClient(api_key="test-key", model="gemini-test")
    assert client.ask_json("sys", "user") == {"a": 1}
    assert len(calls) == 2
    assert "gemini-test" in calls[0][0]
    assert calls[0][1]["x-goog-api-key"] == "test-key"  # ключ в заголовке, не в URL


def test_falls_back_when_primary_overloaded(monkeypatch):
    ok = {"candidates": [{"content": {"parts": [{"text": '{"b": 2}'}]}}]}

    def fake_post(url, headers, json, timeout):
        return FakeResp(503, {}) if "primary" in url else FakeResp(200, ok)

    monkeypatch.setattr(llm.requests, "post", fake_post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    client = llm.GeminiClient(api_key="k", model="primary", fallback_models=["backup"], max_retries=1)
    assert client.ask_json("s", "u") == {"b": 2}
    assert client.used_models == ["backup"]


def test_strong_ask_retries_primary_after_fallback(monkeypatch):
    ok = {"candidates": [{"content": {"parts": [{"text": '{"m": 1}'}]}}]}
    state = {"primary_down": True}
    urls = []

    def fake_post(url, headers, json, timeout):
        urls.append(url)
        if "primary" in url and state["primary_down"]:
            return FakeResp(503, {})
        return FakeResp(200, ok)

    monkeypatch.setattr(llm.requests, "post", fake_post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    client = llm.GeminiClient(api_key="k", model="primary", fallback_models=["backup"], max_retries=0)
    client.ask_json("s", "u")  # основная упала, переключились на запасную
    assert client._chain == ["backup"]
    state["primary_down"] = False
    urls.clear()
    client.ask_json_strong("s", "u")
    assert "primary" in urls[0]  # ключевой шаг снова пробует сильную модель
    assert client._chain == ["backup"]  # обычные шаги остаются на запасной
    assert client.used_models == ["backup", "primary"]


def test_retries_broken_json_and_strips_fences(monkeypatch):
    texts = ['{"criteria": {"обор', '```json\n{"c": 3}\n```']

    def fake_post(url, headers, json, timeout):
        t = texts.pop(0)
        return FakeResp(200, {"candidates": [{"content": {"parts": [{"text": t}]}}]})

    monkeypatch.setattr(llm.requests, "post", fake_post)
    client = llm.GeminiClient(api_key="k", model="m", fallback_models=[])
    assert client.ask_json("s", "u") == {"c": 3}


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(llm.LLMError):
        llm.GeminiClient()
