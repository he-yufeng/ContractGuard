"""Export contract comparisons as Markdown, HTML, PDF, and JSON."""

import json

from click.testing import CliRunner

from contractguard.cli import compare
from contractguard.compare import compare_results
from contractguard.html import generate_comparison_html, write_comparison_pdf
from contractguard.models import AnalysisResult, ContractType, Issue, Severity
from contractguard.report import generate_comparison_markdown


def _issue(
    title: str,
    severity: Severity = Severity.RED,
    redline: str = "",
) -> Issue:
    return Issue(
        title=title,
        severity=severity,
        clause="Section 3",
        quote=f"quote for {title}",
        explanation=f"explanation for {title}",
        suggestion=f"suggestion for {title}",
        redline=redline,
    )


def _result(score: int, grade: str, reds: list[Issue], warns: list[Issue]) -> AnalysisResult:
    return AnalysisResult(
        contract_type=ContractType.LEASE,
        summary="Lease summary.",
        parties=["Tenant", "Landlord"],
        fairness_score=score,
        fairness_grade=grade,
        red_flags=reds,
        warnings=warns,
    )


def _comparison():
    before = _result(
        40,
        "C",
        reds=[_issue("Non-refundable deposit"), _issue("Auto-renewal")],
        warns=[_issue("Late fee", Severity.YELLOW)],
    )
    after = _result(
        75,
        "B",
        reds=[_issue("Auto-renewal")],
        warns=[
            _issue("Late fee", Severity.YELLOW),
            _issue("Short cure period", Severity.YELLOW, redline="Ten business days."),
        ],
    )
    return compare_results(before, after)


def test_comparison_to_json_preserves_delta_and_omits_empty_redlines():
    payload = json.loads(_comparison().to_json())

    assert payload["score_before"] == 40
    assert payload["score_after"] == 75
    assert payload["score_delta"] == 35
    assert payload["grade_before"] == "C"
    assert payload["grade_after"] == "B"
    assert [issue["title"] for issue in payload["resolved_red_flags"]] == [
        "Non-refundable deposit"
    ]
    assert "redline" not in payload["resolved_red_flags"][0]
    assert payload["added_warnings"][0]["redline"] == "Ten business days."


def test_comparison_markdown_lists_changes_and_disclaimer():
    markdown = generate_comparison_markdown(_comparison())

    assert "# ContractGuard Contract Comparison" in markdown
    assert "C (40/100)" in markdown
    assert "B (75/100)" in markdown
    assert "+35" in markdown
    assert "## Red Flags Resolved" in markdown
    assert "### 1. Non-refundable deposit" in markdown
    assert "## New Warnings" in markdown
    assert "### 1. Short cure period" in markdown
    assert "Ten business days." in markdown
    assert "not legal advice" in markdown.lower()


def test_comparison_markdown_reports_no_changes():
    same = _result(80, "B", [], [])
    markdown = generate_comparison_markdown(compare_results(same, same))

    assert "No change in flagged issues between the two versions." in markdown


def test_comparison_html_is_self_contained_and_escaped():
    before = _result(40, "C", [_issue("<script>alert(1)</script>")], [])
    after = _result(75, "B", [], [])
    html_out = generate_comparison_html(compare_results(before, after))

    assert "<title>ContractGuard Contract Comparison</title>" in html_out
    assert "C · 40/100" in html_out
    assert "B · 75/100" in html_out
    assert "+35" in html_out
    assert "Red Flags Resolved" in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "<script>" not in html_out
    assert "http://" not in html_out and "https://" not in html_out


def test_comparison_pdf_fallback_produces_a_real_pdf(tmp_path, monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_weasyprint(name, *args, **kwargs):
        if name == "weasyprint":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_weasyprint)
    out = tmp_path / "comparison.pdf"
    path = write_comparison_pdf(_comparison(), "en", str(out))

    assert path == str(out)
    assert out.read_bytes()[:5] == b"%PDF-"
    import pdfplumber

    with pdfplumber.open(str(out)) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "ContractGuard Contract Comparison" in text
    assert "C (40/100)" in text or "C" in text and "40/100" in text
    assert "Non-refundable deposit" in text
    assert "Short cure period" in text
    assert "+35" in text


def test_compare_cli_exports_each_format(tmp_path, monkeypatch):
    before = tmp_path / "before.txt"
    after = tmp_path / "after.txt"
    before.write_text("before contract", encoding="utf-8")
    after.write_text("after contract", encoding="utf-8")

    before_result = _result(
        40,
        "C",
        [_issue("Non-refundable deposit")],
        [],
    )
    after_result = _result(75, "B", [], [_issue("Short cure period", Severity.YELLOW)])
    monkeypatch.setattr(
        "contractguard.parser.extract_text",
        lambda path, *a, **k: "before contract" if path == str(before) else "after contract",
    )
    monkeypatch.setattr(
        "contractguard.analyzer.analyze_contract",
        lambda **k: before_result if k["contract_text"] == "before contract" else after_result,
    )

    for suffix in ("md", "html", "json", "pdf"):
        output = tmp_path / f"comparison.{suffix}"
        result = CliRunner().invoke(compare, [str(before), str(after), "-o", str(output)])
        assert result.exit_code == 0, result.output
        assert output.exists()
        if suffix == "json":
            data = json.loads(output.read_text(encoding="utf-8"))
            assert data["score_delta"] == 35
        elif suffix == "pdf":
            assert output.read_bytes()[:5] == b"%PDF-"
        elif suffix == "html":
            assert "ContractGuard Contract Comparison" in output.read_text(encoding="utf-8")
        else:
            assert "# ContractGuard Contract Comparison" in output.read_text(encoding="utf-8")


def test_compare_cli_json_stdout_is_plain_json(tmp_path, monkeypatch):
    before = tmp_path / "before.txt"
    after = tmp_path / "after.txt"
    before.write_text("before contract", encoding="utf-8")
    after.write_text("after contract", encoding="utf-8")

    long_title = "Issue " + "x" * 300
    before_result = _result(40, "C", [_issue(long_title)], [])
    after_result = _result(75, "B", [], [])
    monkeypatch.setattr(
        "contractguard.parser.extract_text",
        lambda path, *a, **k: "before contract" if path == str(before) else "after contract",
    )
    monkeypatch.setattr(
        "contractguard.analyzer.analyze_contract",
        lambda **k: before_result if k["contract_text"] == "before contract" else after_result,
    )

    result = CliRunner().invoke(compare, [str(before), str(after), "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["resolved_red_flags"][0]["title"] == long_title
    assert payload["score_delta"] == 35
