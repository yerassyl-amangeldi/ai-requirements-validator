"""Сборка отчёта на русском языке в Markdown."""

from __future__ import annotations

import datetime as dt
import subprocess
from pathlib import Path

from .pipeline import Result
from .prompts import CRITERIA

ROLE_TITLES = {
    "защитник": "Судья-защитник: почему продукт хорош",
    "критик": "Критик: почему продукт плох",
    "конкурент": "Конкурент: почему его продукт лучше",
    "покупатель": "Покупатель: почему он выберет или не выберет продукт",
}


def agent_version(repo_dir: Path) -> str:
    try:
        out = subprocess.run(["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or "нет данных"
    except (OSError, subprocess.SubprocessError):
        return "нет данных"


def _cell(text: object) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ")


def _list(items: list, key_quote: str = "quotes") -> str:
    return "\n".join(f"- {x}" for x in items) if items else "- нет"


def build_report(res: Result, doc_name: str, model: str, version: str) -> str:
    L: list[str] = []
    add = L.append
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    add(f"# Отчёт о проверке требований: {doc_name}\n")
    add("## Паспорт прогона\n")
    add(f"- Название документа: {doc_name}")
    add(f"- Дата прогона: {now}")
    add(f"- Модель: {model}")
    add(f"- Версия агента (коммит): {version}\n")

    add("## Как агент нарезал требования\n")
    add("| ID в отчёте | ID в документе | Краткая формулировка | Цитата |")
    add("| :--- | :--- | :--- | :--- |")
    for r in res.requirements:
        add(f"| {r.report_id} | {_cell(r.doc_id or 'нет')} | {_cell(r.summary)} | {_cell(r.quote)} |")
    add("")

    add("## Проверка каждого требования\n")
    crit_names = list(CRITERIA.keys())
    for r in res.requirements:
        data = res.checks.get(r.report_id, {})
        add(f"### {r.report_id}: {r.summary}\n")
        add(f"> {r.quote}\n")
        if "error" in data:
            add(f"**Проверка не выполнена:** модель не дала корректного ответа ({_cell(data['error'])}). "
                "Требование нужно проверить вручную или повторить прогон.\n")
            continue
        add("| Критерий | Вердикт | Комментарий |")
        add("| :--- | :--- | :--- |")
        criteria = data.get("criteria", {})
        for name in crit_names:
            c = criteria.get(name, {})
            verdict = {"ok": "ок", "violation": "**нарушение**", "not_applicable": "н/п"}.get(
                c.get("verdict", ""), "не оценено")
            add(f"| {name} | {verdict} | {_cell(c.get('comment', ''))} |")
        add("")
        defects = data.get("defects", [])
        # Нарушение без описанного дефекта: добавляем дефект из комментария, чтобы отчёт не противоречил себе.
        named = {d.get("type") for d in defects}
        for name, c in criteria.items():
            if c.get("verdict") == "violation" and name not in named:
                defects.append({"type": name, "severity": "существенный", "quote": r.quote,
                                "explanation": c.get("comment", ""), "suggestion": "см. комментарий к критерию"})
        if defects:
            add("Дефекты:\n")
            for d in defects:
                add(f"- **{d.get('severity', '')}, {d.get('type', '')}.** «{d.get('quote', '')}». "
                    f"{d.get('explanation', '')} Как исправить: {d.get('suggestion', '')}")
            add("")
        else:
            add("Дефектов не найдено.\n")

    sc = res.set_check
    add("## Проверка всего набора требований\n")
    add("**Противоречия:**\n")
    add(_list([f"{'; '.join(x.get('quotes', []))} — {x.get('explanation', '')}"
               for x in sc.get("contradictions", [])]))
    add("\n**Пропуски:**\n")
    add(_list([f"{x.get('where', '')} — {x.get('explanation', '')}" for x in sc.get("gaps", [])]))
    add("\n**Дубли:**\n")
    add(_list([f"{'; '.join(x.get('quotes', []))} — {x.get('explanation', '')}"
               for x in sc.get("duplicates", [])]))
    add("\n**Разные названия одного и того же:**\n")
    add(_list([f"{'; '.join(x.get('quotes', []))} — {x.get('explanation', '')}"
               for x in sc.get("term_inconsistencies", [])]))
    add("")

    mismatches = [a for a in res.acceptance if a.get("match") is False]
    add("### Критерии приёмки против функциональных правил\n")
    add("Агент сам вычисляет ожидаемый результат каждого критерия по правилам документа "
        "и сравнивает с тем, что написано в таблице.\n")
    if res.acceptance:
        add("| Критерий | Правила | Вычислено по правилам | Написано в критерии | Совпадает |")
        add("| :--- | :--- | :--- | :--- | :--- |")
        for a in res.acceptance:
            ok = {True: "да", False: "**нет**"}.get(a.get("match"), "?")
            add(f"| {_cell(a.get('criterion'))} | {_cell('; '.join(a.get('rules', [])))} | "
                f"{_cell(a.get('computed'))} | {_cell(a.get('stated'))} | {ok} |")
        add("")
        for a in mismatches:
            add(f"- **Расхождение.** «{a.get('criterion', '')}»: {a.get('explanation', '')}")
        add("")
    else:
        add("- критерии приёмки не найдены\n")

    add("### Попарная проверка правил на конфликты\n")
    if res.pairs:
        for p in res.pairs:
            add(f"- **Конфликт.** «{p.get('a', '')}» и «{p.get('b', '')}». Сценарий: {p.get('scenario', '')} "
                f"{p.get('explanation', '')} Как устранить: {p.get('suggestion', '')}")
    else:
        add("- конфликтов между парами правил не найдено")
    add("")

    if res.perspectives:
        add("## Взгляд со стороны\n")
        add("Эти разделы написаны моделью по тексту документа и показывают возможные точки зрения. "
            "Это не экспертная оценка рынка.\n")
        for role, title in ROLE_TITLES.items():
            p = res.perspectives.get(role)
            if not p:
                continue
            add(f"### {title}\n")
            add(f"**Вывод:** {p.get('verdict', '')}\n")
            add(_list(p.get("arguments", [])))
            add("")

    # Сводка
    total = len(res.requirements)
    violations = sum(
        1 for data in res.checks.values()
        for c in data.get("criteria", {}).values() if c.get("verdict") == "violation"
    )
    critical = [
        (rid, d) for rid, data in res.checks.items() for d in data.get("defects", [])
        if d.get("severity") == "критичный"
    ]
    add("## Сводка\n")
    add(f"- Требований выделено: {total}")
    failed = [rid for rid, data in res.checks.items() if "error" in data]
    if failed:
        add(f"- Не проверено из-за сбоя модели: {len(failed)} ({', '.join(failed)})")
    add(f"- Нарушений критериев (всего): {violations}")
    add(f"- Критичных дефектов в отдельных требованиях: {len(critical)}")
    add(f"- Противоречий в наборе: {len(sc.get('contradictions', []))}")
    add(f"- Критериев приёмки, не совпадающих с правилами: {len(mismatches)} из {len(res.acceptance)}")
    add(f"- Конфликтов между парами правил: {len(res.pairs)}")
    add(f"- Пропусков в наборе: {len(sc.get('gaps', []))}")
    if critical or mismatches or res.pairs:
        add("\nКритичные дефекты:\n")
        for a in mismatches:
            add(f"- Критерий приёмки противоречит правилам: «{a.get('criterion', '')}» — {a.get('explanation', '')}")
        for p in res.pairs:
            add(f"- Конфликт правил: «{p.get('a', '')}» и «{p.get('b', '')}» — {p.get('explanation', '')}")
        for rid, d in critical:
            add(f"- {rid}: «{d.get('quote', '')}» — {d.get('explanation', '')}")
    add("")

    add("## Итог\n")
    # Расхождение критериев приёмки или конфликт правил делает документ непригодным к тестированию.
    ready = sc.get("ready_for_development") and not mismatches and not res.pairs
    if ready is True:
        add("По мнению агента, документ можно передавать в разработку и тестирование.\n")
    else:
        add("По мнению агента, начинать разработку и тестирование по этому документу "
            "пока не стоит: есть дефекты, которые нужно исправить.\n")
    add("Что исправить в первую очередь:\n")
    fixes = [f"Привести критерий приёмки в соответствие с правилами: «{a.get('criterion', '')}»"
             for a in mismatches]
    fixes += [f"Устранить конфликт: «{p.get('a', '')}» и «{p.get('b', '')}». {p.get('suggestion', '')}"
              for p in res.pairs]
    add(_list(fixes + list(sc.get("top_fixes", []))))
    add("\n*Отчёт сформирован автоматически языковой моделью. Перед решением его нужно проверить человеком.*")
    return "\n".join(L) + "\n"
