"""Запуск: python -m validator <файл_требований.pdf|.md|.txt> <файл_отчёта> [--no-perspectives] [--delay 6]"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .llm import GeminiClient, LLMError
from .pipeline import run_pipeline
from .reader import ReadError, document_title, read_document
from .report import agent_version, build_report

REPO_DIR = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    """Читает .env без внешних зависимостей. Уже заданные переменные не перезаписывает."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Агент проверки требований")
    p.add_argument("input", type=Path, help="файл с требованиями (.pdf, .md или .txt)")
    p.add_argument("output", type=Path, help="куда записать отчёт (.md)")
    p.add_argument("--no-perspectives", action="store_true", help="не строить блок «взгляд со стороны»")
    p.add_argument("--delay", type=float, default=6.0,
                   help="пауза между запросами к модели, сек. (лимиты бесплатного тарифа)")
    args = p.parse_args(argv)

    load_dotenv(REPO_DIR / ".env")
    if not args.input.exists():
        print(f"Файл не найден: {args.input}", file=sys.stderr)
        return 2

    try:
        document = read_document(args.input)
        client = GeminiClient()
        res = run_pipeline(document, client.ask_json, perspectives=not args.no_perspectives,
                           delay=args.delay, ask_strong=client.ask_json_strong)
    except (LLMError, ReadError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    model_info = ", ".join(client.used_models) or client.model
    if client.used_models and client.used_models != [client.model]:
        model_info += f" (основная {client.model} была перегружена, часть ответов дала запасная)"
    doc_name = f"{document_title(document, args.input.name)} (файл {args.input.name})"
    report = build_report(res, doc_name=doc_name, model=model_info,
                          version=agent_version(REPO_DIR))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"Отчёт записан: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
