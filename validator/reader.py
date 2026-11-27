"""Чтение входного документа: PDF, Markdown, текст."""

from __future__ import annotations

from pathlib import Path

SUPPORTED = (".pdf", ".md", ".markdown", ".txt")


class ReadError(RuntimeError):
    pass


def read_document(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _read_pdf(path)
    if suffix in SUPPORTED:
        return path.read_text(encoding="utf-8")
    raise ReadError(f"Формат {suffix or 'без расширения'} не поддерживается. Поддерживаются: {', '.join(SUPPORTED)}")


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise ReadError("Для PDF нужен пакет pypdf: pip install -r requirements.txt") from exc
    reader = PdfReader(str(path))
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    text = "\n\n".join(f"[Страница {i}]\n{t}" for i, t in enumerate(pages, 1) if t)
    if not text.strip():
        raise ReadError("В PDF не найден текст (возможно, это скан). Нужен PDF с текстовым слоем.")
    return text


def document_title(text: str, fallback: str) -> str:
    """Название документа: первый заголовок Markdown или первая непустая строка, иначе имя файла."""
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("[Страница"):
            continue
        title = line.lstrip("#").strip()
        if title and len(title) <= 150:
            return title
        break
    return fallback
