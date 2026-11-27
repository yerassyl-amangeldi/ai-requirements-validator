"""Минимальный клиент Google Gemini API (REST, без SDK).

Ключ читается из переменной окружения GEMINI_API_KEY (можно положить в файл .env).
"""

from __future__ import annotations

import json
import os
import time

import requests

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_FALLBACK = "gemini-3.5-flash,gemini-3.1-flash-lite"
RETRYABLE = (429, 500, 502, 503, 504)


class LLMError(RuntimeError):
    pass


def _parse_json(text: str) -> dict | None:
    """Разбирает JSON-ответ; снимает обёртку ```json ... ```, если модель её добавила."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0]
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


class Overloaded(LLMError):
    """Модель перегружена или упёрлась в лимит после всех повторов."""


class GeminiClient:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 fallback_models: list[str] | None = None,
                 max_retries: int = 3, timeout: int = 120):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self.model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
        if fallback_models is None:
            env = os.environ.get("GEMINI_FALLBACK_MODELS", DEFAULT_FALLBACK)
            fallback_models = [m.strip() for m in env.split(",") if m.strip()]
        self.fallback_models = [m for m in fallback_models if m != self.model]
        # Очередь моделей: перегруженная модель выбывает до конца прогона.
        self._chain = [self.model, *self.fallback_models]
        self.used_models: list[str] = []  # какие модели реально отвечали (для паспорта)
        self.max_retries = max_retries
        self.timeout = timeout
        if not self.api_key or self.api_key.startswith("your_"):
            raise LLMError("Не задан GEMINI_API_KEY. Укажите ключ в файле .env или в переменной окружения.")

    def ask_json_strong(self, system: str, user: str) -> dict:
        """Для ключевых шагов рассуждения: снова пробует модели с начала цепочки (самую сильную),
        даже если раньше прогон переключился на запасную. Потом возвращает прежнюю очередь."""
        saved = self._chain
        self._chain = [self.model, *self.fallback_models]
        try:
            return self.ask_json(system, user)
        finally:
            self._chain = saved

    def ask_json(self, system: str, user: str) -> dict:
        """Отправляет запрос и возвращает разобранный JSON-ответ модели."""
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "maxOutputTokens": 16384,
            },
        }
        # Модель иногда обрывает или портит JSON: повторяем тот же запрос.
        last_bad = ""
        for _ in range(3):
            text = self._ask_text(body)
            parsed = _parse_json(text)
            if parsed is not None:
                return parsed
            last_bad = text
            print("  модель вернула некорректный JSON, повторяю запрос")
        raise LLMError(f"Модель вернула не JSON: {last_bad[:300]}")

    def _ask_text(self, body: dict) -> str:
        text = None
        last_err: LLMError | None = None
        while self._chain:
            model = self._chain[0]
            try:
                text = self._post(body, model)
            except Overloaded as exc:
                last_err = exc
                if len(self._chain) == 1:
                    break  # последняя модель: оставляем её для следующих запросов
                print(f"  модель {model} перегружена, переключаюсь на {self._chain[1]}")
                self._chain.pop(0)
                continue
            if model not in self.used_models:
                self.used_models.append(model)
            break
        if text is None:
            raise last_err or LLMError("Нет ответа модели")
        return text

    def _post(self, body: dict, model: str) -> str:
        url = API_URL.format(model=model)
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        delay = 5
        for attempt in range(self.max_retries + 1):
            try:
                resp = requests.post(url, headers=headers, json=body, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt == self.max_retries:
                    raise Overloaded(f"{model}: сетевая ошибка или таймаут: {exc}") from exc
                print(f"  {model}: нет ответа ({type(exc).__name__}), повтор через {delay} с")
                time.sleep(delay)
                delay *= 2
                continue
            if resp.status_code in RETRYABLE:
                if attempt < self.max_retries:
                    print(f"  {model}: код {resp.status_code}, повтор через {delay} с")
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise Overloaded(f"{model}: Gemini API вернул {resp.status_code}: {resp.text[:200]}")
            if resp.status_code != 200:
                raise LLMError(f"Gemini API вернул {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            try:
                return data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError) as exc:
                raise LLMError(f"Неожиданный формат ответа: {str(data)[:300]}") from exc
        raise LLMError("Исчерпаны повторные попытки")
