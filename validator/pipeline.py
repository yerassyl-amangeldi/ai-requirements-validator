"""Конвейер проверки: нарезка требований, проверка каждого, проверка набора, взгляды со стороны."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from .llm import LLMError
from .prompts import (ACCEPTANCE_SYSTEM, CHECK_SYSTEM, PAIR_SYSTEM, PERSPECTIVE_SCHEMA,
                      PERSPECTIVE_SYSTEM, SET_SYSTEM, SPLIT_SYSTEM)

Ask = Callable[[str, str], dict]  # (system, user) -> JSON-словарь


@dataclass
class Requirement:
    report_id: str  # R-01, R-02 ... в отчёте
    doc_id: str | None  # идентификатор из документа, если был
    quote: str
    summary: str


@dataclass
class Result:
    requirements: list[Requirement] = field(default_factory=list)
    checks: dict[str, dict] = field(default_factory=dict)
    set_check: dict = field(default_factory=dict)
    acceptance: list[dict] = field(default_factory=list)  # проверка критериев приёмки по правилам
    pairs: list[dict] = field(default_factory=list)  # попарные конфликты правил
    perspectives: dict[str, dict] = field(default_factory=dict)


def run_pipeline(document: str, ask: Ask, perspectives: bool = True,
                 delay: float = 0.0, log: Callable[[str], None] = print,
                 ask_strong: Ask | None = None) -> Result:
    """ask_strong — для ключевых шагов (набор, критерии приёмки, конфликты): сильная модель."""
    ask_strong = ask_strong or ask
    res = Result()

    log("Нарезка требований…")
    raw = ask(SPLIT_SYSTEM, f"Документ:\n\n{document}").get("requirements", [])
    for i, item in enumerate(raw, 1):
        res.requirements.append(Requirement(
            report_id=f"R-{i:02d}",
            doc_id=item.get("doc_id") or None,
            quote=item.get("quote", "").strip(),
            summary=item.get("summary", "").strip(),
        ))
    log(f"Выделено требований: {len(res.requirements)}")

    for n, req in enumerate(res.requirements, 1):
        log(f"Проверка {req.report_id} ({n}/{len(res.requirements)})")
        user = (
            f"Требование {req.report_id} (id в документе: {req.doc_id or 'нет'}):\n"
            f"«{req.quote}»\n\nПолный документ для контекста:\n\n{document}"
        )
        try:
            res.checks[req.report_id] = ask(CHECK_SYSTEM, user)
        except LLMError as exc:
            # Сбой одного требования не должен останавливать весь прогон: фиксируем его в отчёте.
            log(f"  {req.report_id}: проверка не выполнена ({exc})")
            res.checks[req.report_id] = {"error": str(exc)[:200]}
        if delay:
            time.sleep(delay)

    log("Проверка набора целиком…")
    res.set_check = ask_strong(SET_SYSTEM, f"Документ:\n\n{document}")
    if delay:
        time.sleep(delay)

    log("Проверка критериев приёмки по правилам…")
    res.acceptance = ask_strong(ACCEPTANCE_SYSTEM, f"Документ:\n\n{document}").get("checks", [])
    if delay:
        time.sleep(delay)

    log("Попарная проверка правил на конфликты…")
    res.pairs = [p for p in ask_strong(PAIR_SYSTEM, f"Документ:\n\n{document}").get("pairs", [])
                 if p.get("conflict")]
    if delay:
        time.sleep(delay)

    if perspectives:
        for role, system in PERSPECTIVE_SYSTEM.items():
            log(f"Взгляд: {role}")
            res.perspectives[role] = ask(system + "\n" + PERSPECTIVE_SCHEMA,
                                         f"Документ:\n\n{document}")
            if delay:
                time.sleep(delay)
    return res
