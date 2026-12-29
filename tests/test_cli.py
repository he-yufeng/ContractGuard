import json

from contractguard.cli import _write_report
from contractguard.models import AnalysisResult, ContractType, Issue, Protection, Severity


def _sample_result() -> AnalysisResult:
    return AnalysisResult(
        contract_type=ContractType.LEASE,
        summary="A one-sided lease.",
        parties=["Tenant", "Landlord"],
        key_terms=["12 months"],
        red_flags=[
            Issue(
                title="Non-refundable deposit",
                severity=Severity.RED,
                clause="Section 3",
                quote="deposit is non-refundable",
                explanation="Deposits are usually refundable.",
                suggestion="Remove the non-refundable language.",
            )
        ],
        warnings=[],
        good_clauses=[
            Protection(
                title="Written notice",
                clause="Section 1",
                explanation="Both sides need written notice.",
            )
        ],
        missing_protections=["Grace period"],
        fairness_score=40,
        fairness_grade="C",
    )


def test_write_report_uses_json_when_json_flag_is_set(tmp_path):
    output = tmp_path / "report.json"

    _write_report(_sample_result(), str(output), json_output=True)

    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["contract_type"] == "lease"
    assert data["red_flags"][0]["title"] == "Non-refundable deposit"


def test_write_report_defaults_to_markdown(tmp_path):
    output = tmp_path / "report.md"

    _write_report(_sample_result(), str(output))

    content = output.read_text(encoding="utf-8")
    assert "# ContractGuard Analysis Report" in content
    assert "Non-refundable deposit" in content


def test_write_report_creates_parent_directories(tmp_path):
    output = tmp_path / "reports" / "lease" / "report.md"

    _write_report(_sample_result(), str(output))

    assert output.exists()


def test_write_report_pdf_suffix_writes_a_real_pdf(tmp_path):
    output = tmp_path / "report.pdf"

    _write_report(_sample_result(), str(output))

    assert output.read_bytes()[:5] == b"%PDF-"
    import pdfplumber

    with pdfplumber.open(str(output)) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "ContractGuard Analysis Report" in text
    assert "Non-refundable deposit" in text


def test_scan_without_json_still_prints_report(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from contractguard.cli import scan

    contract = tmp_path / "lease.txt"
    contract.write_text("a lease", encoding="utf-8")
    monkeypatch.setattr("contractguard.parser.extract_text", lambda *a, **k: "lease text")
    monkeypatch.setattr(
        "contractguard.analyzer.analyze_contract", lambda **k: _sample_result()
    )

    result = CliRunner().invoke(scan, [str(contract), "--no-checklist"])

    assert result.exit_code == 0, result.output
    assert result.exception is None
    assert "Non-refundable deposit" in result.output


def test_write_report_uses_json_for_json_suffix_without_flag(tmp_path):
    output = tmp_path / "report.json"

    _write_report(_sample_result(), str(output))

    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["contract_type"] == "lease"
    assert data["red_flags"][0]["title"] == "Non-refundable deposit"
