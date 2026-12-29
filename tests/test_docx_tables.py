"""DOCX tables and tracked-change cleanup for deterministic statute checks."""

from __future__ import annotations

from contractguard.checklist import detect_jurisdiction, run_checklist
from contractguard.models import StatuteStatus
from contractguard.parser import extract_text, rule_text
from tests.test_parser import _revision_wrapper


def test_extract_docx_keeps_table_rows_in_document_order(tmp_path):
    from docx import Document

    path = tmp_path / "lease-with-table.docx"
    doc = Document()
    doc.add_paragraph("Before the table.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Monthly rent"
    table.cell(0, 1).text = "$3,200.00."
    table.cell(1, 0).text = "Security deposit"
    table.cell(1, 1).text = "$6,400.00."
    doc.add_paragraph("After the table.")
    doc.save(str(path))

    assert extract_text(path) == (
        "Before the table.\n\n"
        "Monthly rent | $3,200.00.\n\n"
        "Security deposit | $6,400.00.\n\n"
        "After the table."
    )


def test_extract_docx_table_text_reaches_ca_deposit_check(tmp_path):
    from docx import Document

    path = tmp_path / "ca-lease.docx"
    doc = Document()
    doc.add_paragraph("Residential lease governed by the laws of the State of California.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Monthly rent"
    table.cell(0, 1).text = "$3,200.00."
    table.cell(1, 0).text = "Security deposit"
    table.cell(1, 1).text = "$6,400.00."
    doc.save(str(path))

    checks = {c.rule_id: c for c in run_checklist(extract_text(path), "lease", "en", jurisdiction="auto")}
    assert checks["us_ca_security_deposit_cap"].status == StatuteStatus.VIOLATION


def test_extract_docx_table_dedupes_merged_cells_and_keeps_revisions(tmp_path):
    from docx import Document

    path = tmp_path / "merged.docx"
    doc = Document()
    table = doc.add_table(rows=2, cols=2)
    merged = table.cell(0, 0).merge(table.cell(0, 1))
    merged.text = "Shared heading"
    cell = table.cell(1, 0)
    paragraph = cell.paragraphs[0]
    paragraph.add_run("Fee: ")
    paragraph._p.append(_revision_wrapper("w:del", ["80"], deleted=True))
    paragraph._p.append(_revision_wrapper("w:ins", ["65"], revision_id=2))
    table.cell(1, 1).text = "per shipment"
    doc.save(str(path))

    text = extract_text(path)
    assert text.count("Shared heading") == 1
    assert "Fee: [deleted: 80][inserted: 65] | per shipment" in text


def test_rule_text_strips_deletions_and_unwraps_insertions():
    text = "Deposit [deleted: is non-refundable] [inserted: is refundable] and [inserted: 24] hours."

    assert rule_text(text) == "Deposit  is refundable and 24 hours."


def test_checklist_ignores_deleted_clause_and_uses_inserted_value():
    text = (
        "Residential lease governed by the laws of the State of California. "
        "The security deposit [deleted: is non-refundable] [inserted: shall be refunded] on move-out. "
        "Landlord may enter with [deleted: 12] [inserted: 24] hours' written notice."
    )

    checks = {c.rule_id: c for c in run_checklist(text, "lease", "en", jurisdiction="auto")}
    assert checks["us_ca_deposit_refundability"].status != StatuteStatus.VIOLATION
    assert checks["us_ca_entry_notice"].status == StatuteStatus.OK


def test_checklist_uses_inserted_probation_and_deleted_cjk_does_not_pick_cn():
    cn_text = "劳动合同期限三年，试用期[deleted: 六][inserted: 七]个月，月工资一万元。"
    cn_checks = {c.rule_id: c for c in run_checklist(cn_text, "employment", "zh", jurisdiction="cn")}
    assert cn_checks["cn_probation_duration_cap"].status == StatuteStatus.VIOLATION

    en_text = (
        "Residential lease governed by the laws of the State of California. "
        "[deleted: 中文草稿] Monthly rent shall be $3,200.00."
    )
    assert detect_jurisdiction(rule_text(en_text)) == "us-ca"
    assert detect_jurisdiction(en_text) == "us-ca"
