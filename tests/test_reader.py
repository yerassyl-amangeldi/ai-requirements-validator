"""Чтение входных файлов."""

from pathlib import Path

import pytest

from validator.reader import ReadError, document_title, read_document

DOC = Path(__file__).resolve().parent.parent / "docs" / "requirements.md"


def test_reads_markdown_and_finds_title():
    text = read_document(DOC)
    assert "Ф-1" in text
    assert document_title(text, "requirements.md") == "Уведомление о расходах по карте"


def test_title_falls_back_to_filename():
    assert document_title("", "file.pdf") == "file.pdf"
    assert document_title("\n[Страница 1]\n# Заголовок", "f") == "Заголовок"


def test_unsupported_format_is_rejected(tmp_path):
    f = tmp_path / "doc.xlsx"
    f.write_text("x")
    with pytest.raises(ReadError):
        read_document(f)


def test_reads_pdf(monkeypatch, tmp_path):
    class Page:
        def __init__(self, t):
            self.t = t

        def extract_text(self):
            return self.t

    class FakeReader:
        def __init__(self, path):
            self.pages = [Page("# Заголовок PDF\nФ-1. Требование"), Page(""), Page("Ф-2. Второе")]

    import pypdf
    monkeypatch.setattr(pypdf, "PdfReader", FakeReader)
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"%PDF")
    text = read_document(f)
    assert "[Страница 1]" in text and "[Страница 3]" in text and "[Страница 2]" not in text
    assert document_title(text, "doc.pdf") == "Заголовок PDF"


def test_scanned_pdf_without_text_is_rejected(monkeypatch, tmp_path):
    class FakeReader:
        def __init__(self, path):
            self.pages = []

    import pypdf
    monkeypatch.setattr(pypdf, "PdfReader", FakeReader)
    f = tmp_path / "scan.pdf"
    f.write_bytes(b"%PDF")
    with pytest.raises(ReadError):
        read_document(f)
