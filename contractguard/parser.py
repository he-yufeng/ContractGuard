"""Document parsing: extract text from PDF, DOCX, TXT, and image files."""

from __future__ import annotations

import re
from pathlib import Path

# Below this many characters of embedded text across the whole PDF we treat the
# document as image-only and try OCR instead of trusting the stray header or
# watermark line some scans carry.
_IMAGE_ONLY_TEXT_THRESHOLD = 50


def extract_text(file_path: str | Path) -> str:
    """Extract text content from a document file.

    Supports: .pdf, .docx, .txt, .md, .rtf
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    suffix = path.suffix.lower()

    if suffix == ".pdf":
        return _extract_pdf(path)
    elif suffix == ".docx":
        return _extract_docx(path)
    elif suffix == ".rtf":
        return _extract_rtf(path)
    elif suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="replace")
    else:
        raise ValueError(
            f"Unsupported file type: {suffix}. "
            f"Supported: .pdf, .docx, .txt, .md, .rtf"
        )


_RTF_CODEPAGES = {
    932: "cp932",
    936: "cp936",
    949: "cp949",
    950: "cp950",
    1250: "cp1250",
    1251: "cp1251",
    1252: "cp1252",
    65001: "utf-8",
}
_RTF_SKIP_DESTINATIONS = frozenset({
    "annotation",
    "atnauthor",
    "atnicn",
    "atnid",
    "atnref",
    "atntime",
    "bkmkend",
    "bkmkstart",
    "colortbl",
    "colorschememapping",
    "datastore",
    "docvar",
    "filetbl",
    "fldinst",
    "fonttbl",
    "footer",
    "footerf",
    "footerl",
    "footerr",
    "footnote",
    "ftnsepc",
    "ftnsep",
    "generator",
    "header",
    "headerf",
    "headerl",
    "headerr",
    "info",
    "latentstyles",
    "listoverridetable",
    "listtable",
    "nonshppict",
    "object",
    "objdata",
    "pgdsctbl",
    "pict",
    "revtbl",
    "rsidtbl",
    "shpinst",
    "shppict",
    "shprslt",
    "stylesheet",
    "template",
    "themedata",
    "xmlclose",
    "xmlnstbl",
    "xmlopen",
})
_RTF_SYMBOLS = {
    45: "",
    92: "\\",
    95: "-",
    123: "{",
    125: "}",
    126: "\u00a0",
}


def _rtf_skip_fallback(data: bytes, pos: int, count: int) -> int:
    """Skip the ANSI fallback characters that follow an RTF \\uN escape."""
    size = len(data)
    for _ in range(count):
        if pos + 4 <= size and data[pos] == 92 and data[pos + 1] == 39:
            try:
                int(data[pos + 2 : pos + 4], 16)
            except ValueError:
                break
            pos += 4
        elif pos < size and data[pos] not in b"\\{}\r\n":
            pos += 1
        else:
            break
    return pos


def _extract_rtf(path: Path) -> str:
    """Extract visible text from an RTF document using its control syntax.

    Skips font/stylesheet/info/picture destinations, decodes \\uN Unicode and
    codepage-aware \\'hh byte escapes, and keeps paragraph/tab escapes. This
    covers the Word and LibreOffice contract files in the project's scope; it
    is not a renderer for embedded objects or nested tables.
    """
    data = path.read_bytes()
    out: list[str] = []
    pending = bytearray()
    frames = [{"ignored": False, "uc": 1, "codepage": "cp1252"}]

    def current() -> dict:
        return frames[-1]

    def flush() -> None:
        if not pending:
            return
        if not current()["ignored"]:
            out.append(bytes(pending).decode(current()["codepage"], errors="replace"))
        pending.clear()

    def emit(text: str) -> None:
        flush()
        if text and not current()["ignored"]:
            out.append(text)

    i = 0
    size = len(data)
    while i < size:
        byte = data[i]
        if byte == 123:  # {
            flush()
            parent = current()
            frames.append(
                {
                    "ignored": parent["ignored"],
                    "uc": parent["uc"],
                    "codepage": parent["codepage"],
                }
            )
            i += 1
            continue
        if byte == 125:  # }
            flush()
            if len(frames) > 1:
                frames.pop()
            i += 1
            continue
        if byte in (10, 13):
            i += 1
            continue
        if byte == 92:  # backslash
            if i + 1 >= size:
                break
            nxt = data[i + 1]
            if (65 <= nxt <= 90) or (97 <= nxt <= 122):
                j = i + 1
                while j < size and ((65 <= data[j] <= 90) or (97 <= data[j] <= 122)):
                    j += 1
                word = data[i + 1 : j].decode("ascii")
                k = j
                sign = 1
                if k < size and data[k] == 45:
                    sign = -1
                    k += 1
                digits_start = k
                while k < size and 48 <= data[k] <= 57:
                    k += 1
                number = int(data[digits_start:k]) * sign if k > digits_start else None
                if k < size and data[k] == 32:
                    k += 1
                if word == "ansicpg" and number is not None:
                    current()["codepage"] = _RTF_CODEPAGES.get(number, "cp1252")
                elif word == "uc" and number is not None:
                    current()["uc"] = max(0, number)
                elif word in _RTF_SKIP_DESTINATIONS:
                    current()["ignored"] = True
                elif word == "bin" and number is not None:
                    k = min(size, k + max(0, number))
                elif word == "u" and number is not None:
                    flush()
                    codepoint = number + 65536 if number < 0 else number
                    if not current()["ignored"]:
                        out.append(chr(codepoint) if 0 <= codepoint <= 0x10FFFF else "\ufffd")
                    k = _rtf_skip_fallback(data, k, current()["uc"])
                elif word in ("par", "line"):
                    emit("\n")
                elif word == "tab":
                    emit("\t")
                elif word == "emdash":
                    emit("\u2014")
                elif word == "endash":
                    emit("-")
                elif word in ("lquote", "rquote"):
                    emit("'")
                elif word in ("ldblquote", "rdblquote"):
                    emit('"')
                elif word == "bullet":
                    emit("*")
                i = k
                continue
            if nxt == 39 and i + 4 <= size:  # \'hh
                try:
                    value = int(data[i + 2 : i + 4], 16)
                except ValueError:
                    i += 2
                    continue
                if not current()["ignored"]:
                    pending.append(value)
                i += 4
                continue
            i += 2
            if nxt == 42:  # \* ignorable destination
                current()["ignored"] = True
            elif nxt in _RTF_SYMBOLS:
                emit(_RTF_SYMBOLS[nxt])
            continue
        if not current()["ignored"]:
            pending.append(byte)
        i += 1
    flush()
    return "".join(out).strip()


def _extract_pdf(path: Path) -> str:
    """Extract text from a PDF file, falling back to OCR for image-only scans."""
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber is required for PDF files: pip install pdfplumber")

    text_parts = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)

    text = "\n\n".join(text_parts)
    if len(text.strip()) >= _IMAGE_ONLY_TEXT_THRESHOLD:
        return text

    # No (or only trace amounts of) embedded text: this is a scanned PDF.
    return _ocr_pdf(path)


def _ocr_guidance(path: Path) -> str:
    return (
        f"Could not extract text from PDF: {path}. "
        "The PDF appears to be a scan or photo of a document. OCR can read it, "
        "but it needs two things installed: the Python side (`pip install "
        '"contractguard[ocr]"`) and the Tesseract engine itself '
        "(macOS: `brew install tesseract tesseract-lang`; Debian/Ubuntu: "
        "`apt install tesseract-ocr tesseract-ocr-chi-sim`)."
    )


def _tesseract_languages() -> str:
    """Pick the OCR language set: Chinese + English when the language pack
    exists, English otherwise. Contracts in this project's scope are mostly
    Chinese or bilingual, and asking for a missing pack fails the whole run."""
    import pytesseract

    available = set(pytesseract.get_languages())
    if "chi_sim" in available:
        return "chi_sim+eng"
    return "eng"


def _ocr_pdf(path: Path) -> str:
    """OCR an image-only PDF: render each page at 300 dpi and read it.

    pypdfium2 renders without any system dependency; pytesseract drives the
    Tesseract binary, which is the one piece the user must install themselves.
    """
    try:
        import pytesseract
    except ImportError:
        raise ValueError(_ocr_guidance(path) + " (pytesseract is not installed.)")
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise ValueError(_ocr_guidance(path) + " (pypdfium2 is not installed.)")

    try:
        languages = _tesseract_languages()
    except pytesseract.TesseractNotFoundError:
        raise ValueError(_ocr_guidance(path) + " (the tesseract binary was not found on PATH.)")

    text_parts: list[str] = []
    with pdfium.PdfDocument(str(path)) as pdf:
        for page in pdf:
            image = page.render(scale=300 / 72).to_pil()
            page_text = pytesseract.image_to_string(image, lang=languages)
            if page_text and page_text.strip():
                text_parts.append(page_text.strip())

    if not text_parts:
        raise ValueError(
            f"OCR could not read any text from {path} either. "
            "The scan may be too low-resolution, rotated, or handwritten."
        )
    return "\n\n".join(text_parts)


_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_W_DELETED = {f"{_W_NS}del", f"{_W_NS}moveFrom"}
_W_INSERTED = {f"{_W_NS}ins", f"{_W_NS}moveTo"}
_W_TEXT = {f"{_W_NS}t", f"{_W_NS}delText"}
_W_BREAKS = {f"{_W_NS}br", f"{_W_NS}cr"}
_DELETED_MARKER_RE = re.compile(r"\[deleted: (?:(?!\]).)*\]")
_INSERTED_MARKER_RE = re.compile(r"\[inserted: ((?:(?!\]).)*)\]")


def rule_text(text: str) -> str:
    """Return the effective text for deterministic rules.

    Tracked deletions are removed and insertions are unwrapped; the raw
    extractor keeps both markers for the LLM review.
    """
    without_deleted = _DELETED_MARKER_RE.sub("", text)
    return _INSERTED_MARKER_RE.sub(r"\1", without_deleted)


def _docx_paragraph_text(paragraph) -> str:
    """Return a paragraph's text in document order, preserving tracked changes.

    python-docx's ``paragraph.text`` only reads direct runs, so it drops both
    ``w:ins`` insertions and ``w:del``/``w:delText`` deletions. Walk the XML and
    annotate those spans so the review model sees both the original and the
    proposed wording instead of a sentence with its numbers missing.
    """
    element = paragraph._p
    if not any(node.tag in _W_DELETED | _W_INSERTED for node in element.iter()):
        return paragraph.text

    segments: list[tuple[str | None, str]] = []

    def add(mode: str | None, text: str) -> None:
        if not text:
            return
        if segments and segments[-1][0] == mode:
            segments[-1] = (mode, segments[-1][1] + text)
        else:
            segments.append((mode, text))

    def walk(node, mode: str | None = None) -> None:
        tag = node.tag
        if tag in _W_DELETED:
            mode = "deleted"
        elif tag in _W_INSERTED and mode != "deleted":
            mode = "inserted"
        if tag in _W_TEXT:
            add(mode, node.text or "")
        elif tag == f"{_W_NS}tab":
            add(mode, "\t")
        elif tag in _W_BREAKS:
            add(mode, "\n")
        for child in node:
            walk(child, mode)

    walk(element)
    rendered = []
    for mode, text in segments:
        if mode == "deleted":
            rendered.append(f"[deleted: {text}]")
        elif mode == "inserted":
            rendered.append(f"[inserted: {text}]")
        else:
            rendered.append(text)
    return "".join(rendered)


def _docx_table_lines(table) -> list[str]:
    """Render a DOCX table row by row, preserving nested tables and merged cells."""
    lines: list[str] = []
    for row in table.rows:
        cells: list[str] = []
        seen: set[int] = set()
        for cell in row.cells:
            if id(cell._tc) in seen:
                continue
            seen.add(id(cell._tc))
            parts: list[str] = []
            for paragraph in cell.paragraphs:
                text = _docx_paragraph_text(paragraph)
                if text.strip():
                    parts.append(text)
            for nested in cell.tables:
                parts.extend(_docx_table_lines(nested))
            if parts:
                cells.append(" ".join(parts))
        if cells:
            lines.append(" | ".join(cells))
    return lines


def _extract_docx(path: Path) -> str:
    """Extract text from a DOCX file in document order, including tables."""
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        raise ImportError("python-docx is required for DOCX files: pip install python-docx")

    doc = Document(str(path))
    paragraphs: list[str] = []
    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            text = _docx_paragraph_text(Paragraph(child, doc))
            if text.strip():
                paragraphs.append(text)
        elif child.tag == qn("w:tbl"):
            paragraphs.extend(_docx_table_lines(Table(child, doc)))
    return "\n\n".join(paragraphs)
