"""Проверка конвейера на заглушке модели (без обращения к API)."""

from pathlib import Path

from validator.pipeline import run_pipeline
from validator.prompts import ACCEPTANCE_SYSTEM, PAIR_SYSTEM, PERSPECTIVE_SYSTEM, SET_SYSTEM, SPLIT_SYSTEM
from validator.report import build_report

DOC = Path(__file__).resolve().parent.parent / "docs" / "requirements.md"


def fake_ask(system: str, user: str) -> dict:
    if system == SPLIT_SYSTEM:
        return {"requirements": [
            {"doc_id": "Ф-1", "quote": "задаёт целый порог от 1 000 до 1 000 000 ₸", "summary": "Порог"},
            {"doc_id": None, "quote": "передаёт push в течение минуты", "summary": "Срок push"},
        ]}
    if system == SET_SYSTEM:
        return {"contradictions": [], "gaps": [{"where": "ошибки push", "explanation": "не описано"}],
                "duplicates": [], "term_inconsistencies": [], "ready_for_development": False,
                "top_fixes": ["Описать ошибки push"]}
    if system == ACCEPTANCE_SYSTEM:
        return {"checks": [
            {"criterion": "Покупка 31 января", "rules": ["Ф-2"], "computed": "январь",
             "stated": "февраль", "match": False, "explanation": "по Ф-2 месяц по дате покупки"},
            {"criterion": "Перевести 500 ₸", "rules": ["Ф-2"], "computed": "19 900",
             "stated": "19 900", "match": True, "explanation": "совпадает"},
        ]}
    if system == PAIR_SYSTEM:
        return {"pairs": [
            {"a": "максимум один push", "b": "независимо от истории", "scenario": "s",
             "conflict": True, "explanation": "второй push в месяце", "suggestion": "уточнить"},
            {"a": "x", "b": "y", "scenario": "s", "conflict": False, "explanation": "", "suggestion": ""},
        ]}
    if system in PERSPECTIVE_SYSTEM.values() or any(system.startswith(s) for s in PERSPECTIVE_SYSTEM.values()):
        return {"verdict": "тест", "arguments": ["аргумент"]}
    # проверка одного требования
    return {"criteria": {"проверяемость": {"verdict": "violation", "comment": "нет критерия"}},
            "defects": [{"type": "проверяемость", "severity": "критичный",
                         "quote": "в течение минуты", "explanation": "нет способа измерить",
                         "suggestion": "указать 60 секунд от события до отправки"}]}


def test_pipeline_and_report_have_required_sections():
    res = run_pipeline(DOC.read_text(encoding="utf-8"), fake_ask, perspectives=True, delay=0, log=lambda m: None)
    assert len(res.requirements) == 2
    assert res.requirements[0].report_id == "R-01"
    assert res.requirements[1].doc_id is None
    assert set(res.perspectives) == set(PERSPECTIVE_SYSTEM)

    report = build_report(res, doc_name="requirements.md", model="test-model", version="abc123")
    for section in ["## Паспорт прогона", "## Как агент нарезал требования", "## Проверка каждого требования",
                    "## Проверка всего набора требований", "## Сводка", "## Итог", "## Взгляд со стороны"]:
        assert section in report
    assert "abc123" in report
    assert "Ф-1" in report
    assert "**нарушение**" in report
    assert "Критичных дефектов в отдельных требованиях: 2" in report
    assert "не стоит" in report  # ready_for_development = False
    assert len(res.acceptance) == 2
    assert len(res.pairs) == 1  # пары без конфликта отбрасываются
    assert "Критериев приёмки, не совпадающих с правилами: 1 из 2" in report
    assert "Конфликтов между парами правил: 1" in report
    assert "Критерий приёмки противоречит правилам: «Покупка 31 января»" in report


def test_one_failed_requirement_does_not_stop_run():
    from validator.llm import LLMError
    from validator.prompts import CHECK_SYSTEM

    calls = {"n": 0}

    def ask(system, user):
        if system == CHECK_SYSTEM:
            calls["n"] += 1
            if calls["n"] == 1:
                raise LLMError("битый JSON")
        return fake_ask(system, user)

    res = run_pipeline("текст", ask, perspectives=False, delay=0, log=lambda m: None)
    report = build_report(res, doc_name="x.md", model="m", version="v")
    assert "Проверка не выполнена" in report
    assert "Не проверено из-за сбоя модели: 1 (R-01)" in report
    assert "## Итог" in report


def test_mismatch_blocks_readiness_even_if_set_check_says_ready():
    def ask(system, user):
        if system == SET_SYSTEM:
            return {"ready_for_development": True}
        return fake_ask(system, user)

    res = run_pipeline("текст", ask, perspectives=False, delay=0, log=lambda m: None)
    report = build_report(res, doc_name="x.md", model="m", version="v")
    assert "не стоит" in report


def test_perspectives_can_be_skipped():
    res = run_pipeline("текст", fake_ask, perspectives=False, delay=0, log=lambda m: None)
    assert res.perspectives == {}
    report = build_report(res, doc_name="x.md", model="m", version="v")
    assert "## Взгляд со стороны" not in report
