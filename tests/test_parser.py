"""Tests for document parsing."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from contractguard.parser import extract_text

EXAMPLES_DIR = Path(__file__).parent.parent / "examples"


def test_extract_txt():
    """Test extracting text from a .txt file."""
    text = extract_text(EXAMPLES_DIR / "sample_lease.txt")
    assert "RESIDENTIAL LEASE AGREEMENT" in text
    assert "SECURITY DEPOSIT" in text
    assert len(text) > 100


def test_extract_nonexistent_file():
    """Test error handling for nonexistent file."""
    with pytest.raises(FileNotFoundError):
        extract_text("/nonexistent/path/file.txt")


def test_extract_unsupported_format(tmp_path):
    """Test error handling for unsupported file format."""
    fake_file = tmp_path / "test.xyz"
    fake_file.write_text("hello")
    with pytest.raises(ValueError, match="Unsupported file type"):
        extract_text(fake_file)


def test_extract_pdf_without_text_points_at_ocr_install(tmp_path, monkeypatch):
    fake_file = tmp_path / "scan.pdf"
    fake_file.write_bytes(b"%PDF-1.4\n")

    class EmptyPage:
        def extract_text(self):
            return None

    class EmptyPdf:
        pages = [EmptyPage()]

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    fake_pdfplumber = SimpleNamespace(open=lambda _path: EmptyPdf())
    monkeypatch.setitem(sys.modules, "pdfplumber", fake_pdfplumber)
    # no pytesseract on this host: the error must say how to get OCR working
    monkeypatch.setitem(sys.modules, "pytesseract", None)

    with pytest.raises(ValueError) as exc_info:
        extract_text(fake_file)

    message = str(exc_info.value)
    assert "contractguard[ocr]" in message
    assert "tesseract" in message.lower()


def test_pdf_with_real_text_does_not_touch_ocr(tmp_path, monkeypatch):
    fake_file = tmp_path / "text.pdf"
    fake_file.write_bytes(b"%PDF-1.4\n")

    class TextPage:
        def extract_text(self):
            return "RESIDENTIAL LEASE AGREEMENT " * 5

    class TextPdf:
        pages = [TextPage()]

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def _fail_ocr(_path):
        raise AssertionError("OCR must not run when embedded text is enough")

    monkeypatch.setitem(
        sys.modules, "pdfplumber", SimpleNamespace(open=lambda _path: TextPdf())
    )
    monkeypatch.setattr("contractguard.parser._ocr_pdf", _fail_ocr)

    assert "RESIDENTIAL LEASE AGREEMENT" in extract_text(fake_file)


def test_ocr_path_joins_pages_and_picks_languages(tmp_path, monkeypatch):
    from contractguard import parser

    fake_file = tmp_path / "scan.pdf"
    fake_file.write_bytes(b"%PDF-1.4\n")

    class FakePage:
        def render(self, scale):
            return SimpleNamespace(to_pil=lambda: object())

    class FakePdf:
        def __enter__(self):
            return [FakePage(), FakePage()]

        def __exit__(self, exc_type, exc, tb):
            return False

    seen_langs = []

    def fake_image_to_string(_image, lang=None):
        seen_langs.append(lang)
        return "第 1 条 租金"

    fake_tesseract = SimpleNamespace(
        get_languages=lambda: ["eng", "chi_sim", "osd"],
        image_to_string=fake_image_to_string,
        TesseractNotFoundError=RuntimeError,
    )
    monkeypatch.setitem(sys.modules, "pytesseract", fake_tesseract)
    monkeypatch.setitem(
        sys.modules,
        "pypdfium2",
        SimpleNamespace(PdfDocument=lambda _p: FakePdf()),
    )

    text = parser._ocr_pdf(fake_file)
    assert text.count("第 1 条 租金") == 2
    assert seen_langs == ["chi_sim+eng", "chi_sim+eng"]


def test_ocr_language_falls_back_to_english(tmp_path, monkeypatch):
    from contractguard import parser

    fake_tesseract = SimpleNamespace(get_languages=lambda: ["eng", "osd"])
    monkeypatch.setitem(sys.modules, "pytesseract", fake_tesseract)
    assert parser._tesseract_languages() == "eng"


def test_ocr_missing_binary_is_actionable(tmp_path, monkeypatch):
    from contractguard import parser

    fake_file = tmp_path / "scan.pdf"
    fake_file.write_bytes(b"%PDF-1.4\n")

    class NotFoundError(Exception):
        pass

    def raise_not_found():
        raise NotFoundError("tesseract is not installed or it's not in your PATH")

    fake_tesseract = SimpleNamespace(
        get_languages=raise_not_found,
        TesseractNotFoundError=NotFoundError,
    )
    monkeypatch.setitem(sys.modules, "pytesseract", fake_tesseract)
    monkeypatch.setitem(sys.modules, "pypdfium2", SimpleNamespace())

    with pytest.raises(ValueError) as exc_info:
        parser._ocr_pdf(fake_file)
    assert "brew install tesseract" in str(exc_info.value) or "apt install" in str(exc_info.value)


def test_extract_nda():
    """Test extracting text from NDA sample."""
    text = extract_text(EXAMPLES_DIR / "sample_nda.txt")
    assert "NON-DISCLOSURE AGREEMENT" in text
    assert "Confidential Information" in text


def _revision_run(text: str, *, deleted: bool = False):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    run = OxmlElement("w:r")
    content = OxmlElement("w:delText" if deleted else "w:t")
    content.text = text
    content.set(qn("xml:space"), "preserve")
    run.append(content)
    return run


def _revision_wrapper(tag: str, parts: list[str], *, deleted: bool = False, revision_id: int = 1):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    wrapper = OxmlElement(tag)
    wrapper.set(qn("w:id"), str(revision_id))
    wrapper.set(qn("w:author"), "Tester")
    for part in parts:
        wrapper.append(_revision_run(part, deleted=deleted))
    return wrapper


def test_extract_docx_preserves_tracked_insertions_and_deletions(tmp_path):
    from docx import Document

    path = tmp_path / "tracked.docx"
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run("Fee: ")
    paragraph._p.append(_revision_wrapper("w:del", ["8", "0"], deleted=True))
    paragraph._p.append(_revision_wrapper("w:ins", ["65"], revision_id=2))
    paragraph.add_run(" per shipment.")
    doc.add_paragraph("Normal clause stays unchanged.")
    doc.save(str(path))

    assert extract_text(path) == (
        "Fee: [deleted: 80][inserted: 65] per shipment.\n\n"
        "Normal clause stays unchanged."
    )


def test_extract_docx_handles_one_sided_revisions(tmp_path):
    from docx import Document

    path = tmp_path / "one-sided.docx"
    doc = Document()
    insertion = doc.add_paragraph()
    insertion.add_run("Payment is due ")
    insertion._p.append(_revision_wrapper("w:ins", ["within 7 days"], revision_id=1))
    insertion.add_run(".")
    deletion = doc.add_paragraph()
    deletion.add_run("Late fee: ")
    deletion._p.append(_revision_wrapper("w:del", ["5"], deleted=True, revision_id=2))
    deletion.add_run("%.")
    doc.save(str(path))

    assert extract_text(path) == (
        "Payment is due [inserted: within 7 days].\n\n"
        "Late fee: [deleted: 5]%."
    )


def test_extract_docx_without_revisions_keeps_plain_paragraphs(tmp_path):
    from docx import Document

    path = tmp_path / "plain.docx"
    doc = Document()
    doc.add_paragraph("A regular contract paragraph.")
    doc.add_paragraph("Second paragraph.")
    doc.save(str(path))

    assert extract_text(path) == "A regular contract paragraph.\n\nSecond paragraph."


def test_extract_rtf_skips_metadata_and_decodes_escapes(tmp_path):
    path = tmp_path / "lease.rtf"
    path.write_text(
        r"{\rtf1\ansi\ansicpg1252{\fonttbl{\f0 Arial;}}"
        r"{\colortbl;\red0\green0\blue0;}{\*\generator ContractGuard test;}"
        r"\pard\b Lease Agreement\b0\par "
        r"Fee \{net\} is due in 7 days.\tab Tenant \\ Landlord\par}",
        encoding="ascii",
    )

    assert extract_text(path) == (
        "Lease Agreement\nFee {net} is due in 7 days.\tTenant \\ Landlord"
    )


def test_extract_rtf_decodes_codepage_chinese(tmp_path):
    path = tmp_path / "lease-cn.rtf"
    escaped = "".join(f"\\'{byte:02x}" for byte in "租赁合同".encode("gbk"))
    escaped_tail = "".join(f"\\'{byte:02x}" for byte in "第二十条".encode("gbk"))
    path.write_text(
        r"{\rtf1\ansi\ansicpg936 " + escaped + r"\par " + escaped_tail + r"\par}",
        encoding="ascii",
    )

    assert extract_text(path) == "租赁合同\n第二十条"


def test_extract_rtf_decodes_unicode_with_fallback(tmp_path):
    characters = "试用期"
    escapes = []
    for char in characters:
        codepoint = ord(char)
        signed = codepoint if codepoint < 0x8000 else codepoint - 0x10000
        escapes.append(f"\\u{signed}?")
    path = tmp_path / "unicode.rtf"
    path.write_text(
        r"{\rtf1\ansi\uc1 " + "".join(escapes) + r"\par}",
        encoding="ascii",
    )

    assert extract_text(path) == characters


def test_extract_rtf_keeps_checklist_verdicts(tmp_path):
    from contractguard.checklist import run_checklist
    from contractguard.models import StatuteStatus

    text = "劳动合同期限三年，试用期八个月，月工资一万元。"
    escapes = []
    for char in text:
        if ord(char) < 128:
            escapes.append(char)
        else:
            codepoint = ord(char)
            signed = codepoint if codepoint < 0x8000 else codepoint - 0x10000
            escapes.append(f"\\u{signed}?")
    path = tmp_path / "labor.rtf"
    path.write_text(r"{\rtf1\ansi\uc1 " + "".join(escapes) + r"\par}", encoding="ascii")

    extracted = extract_text(path)
    assert extracted == text
    expected = {c.rule_id: c.status for c in run_checklist(text, "employment", "zh")}
    actual = {c.rule_id: c.status for c in run_checklist(extracted, "employment", "zh")}
    assert actual == expected
    assert actual["cn_probation_duration_cap"] == StatuteStatus.VIOLATION
