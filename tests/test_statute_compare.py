"""Offline deterministic comparison of statute checks between two contract versions."""

from __future__ import annotations

import json

from click.testing import CliRunner

from contractguard.cli import compare
from contractguard.html import generate_statute_comparison_html
from contractguard.models import ChecklistReport, StatuteCheck, StatuteStatus
from contractguard.statute_compare import compare_checklists

CLEAN_LEASE = (
    "RESIDENTIAL LEASE governed by the laws of the State of California. "
    "Monthly rent shall be $3,200.00. "
    "Tenant shall pay a security deposit of $3,200.00, which is refundable."
)

HOSTILE_LEASE = (
    "RESIDENTIAL LEASE governed by the laws of the State of California. "
    "Monthly rent shall be $3,200.00. "
    "Tenant shall pay a security deposit of $6,400.00, non-refundable."
)


def _check(
    rule_id: str,
    status: StatuteStatus,
    *,
    title: str = "Rule",
    detail: str = "detail",
    quote: str = "",
) -> StatuteCheck:
    return StatuteCheck(
        rule_id=rule_id,
        title=title,
        basis="Test statute",
        status=status,
        detail=detail,
        quote=quote,
    )


def _report(file: str, *checks: StatuteCheck) -> ChecklistReport:
    return ChecklistReport(
        file=file,
        contract_type="lease",
        jurisdiction="us-ca",
        statute_checks=list(checks),
    )


def test_compare_checklists_classifies_status_transitions_and_orders_changes():
    before = _report(
        "v1.txt",
        _check("resolved-rule", StatuteStatus.VIOLATION, title="Resolved"),
        _check("regression-rule", StatuteStatus.OK, title="Regression"),
        _check("changed-rule", StatuteStatus.UNKNOWN, title="Changed"),
        _check("same-rule", StatuteStatus.OK, title="Same"),
        _check("dropped-rule", StatuteStatus.OK, title="Dropped"),
    )
    after = _report(
        "v2.txt",
        _check("resolved-rule", StatuteStatus.OK, title="Resolved"),
        _check("regression-rule", StatuteStatus.VIOLATION, title="Regression"),
        _check("changed-rule", StatuteStatus.OK, title="Changed"),
        _check("same-rule", StatuteStatus.OK, title="Same"),
        _check("added-rule", StatuteStatus.UNKNOWN, title="Added"),
    )

    comparison = compare_checklists(before, after)

    assert [(change.rule_id, change.kind) for change in comparison.changes] == [
        ("regression-rule", "regression"),
        ("resolved-rule", "resolved"),
        ("changed-rule", "changed"),
        ("added-rule", "added"),
        ("dropped-rule", "dropped"),
    ]
    assert comparison.summary() == {
        "rules": 6,
        "regressions": 1,
        "resolved": 1,
        "changed": 1,
        "added": 1,
        "dropped": 1,
        "unchanged": 1,
    }
    assert comparison.has_regressions is True

    payload = json.loads(comparison.to_json())
    assert payload["before_file"] == "v1.txt"
    assert payload["after_file"] == "v2.txt"
    assert payload["contract_type"] == "lease"
    assert payload["jurisdiction"] == "us-ca"
    assert payload["summary"] == comparison.summary()
    regression = payload["changes"][0]
    assert regression["change"] == "regression"
    assert regression["before"]["status"] == "ok"
    assert regression["after"]["status"] == "violation"
    added = next(item for item in payload["changes"] if item["rule_id"] == "added-rule")
    assert added["before"] is None
    assert added["after"]["title"] == "Added"


def test_compare_cli_requires_no_llm_and_reports_regressions(tmp_path, monkeypatch):
    before = tmp_path / "v1.txt"
    after = tmp_path / "v2.txt"
    before.write_text(CLEAN_LEASE, encoding="utf-8")
    after.write_text(HOSTILE_LEASE, encoding="utf-8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(
        "contractguard.analyzer.analyze_contract",
        lambda **_: (_ for _ in ()).throw(AssertionError("statute compare must not call the LLM")),
    )
    runner = CliRunner()

    result = runner.invoke(
        compare,
        [
            str(before), str(after),
            "--statute-only", "--jurisdiction", "us-ca", "--contract-type", "lease", "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    changes = {item["rule_id"]: item["change"] for item in payload["changes"]}
    assert changes["us_ca_security_deposit_cap"] == "regression"
    assert changes["us_ca_deposit_refundability"] == "regression"
    assert payload["summary"]["regressions"] == 2

    gated = runner.invoke(
        compare,
        [
            str(before), str(after),
            "--statute-only", "--jurisdiction", "us-ca", "--contract-type", "lease",
            "--fail-on-regression",
        ],
    )
    assert gated.exit_code == 1
    assert "Regression" in gated.output or "regression" in gated.output

    reversed_result = runner.invoke(
        compare,
        [
            str(after), str(before),
            "--statute-only", "--jurisdiction", "us-ca", "--contract-type", "lease",
            "--fail-on-regression", "--json",
        ],
    )
    assert reversed_result.exit_code == 0, reversed_result.output
    reversed_payload = json.loads(reversed_result.stdout)
    kinds = {item["rule_id"]: item["change"] for item in reversed_payload["changes"]}
    assert kinds["us_ca_security_deposit_cap"] == "resolved"
    assert kinds["us_ca_deposit_refundability"] == "resolved"


def test_compare_cli_statute_only_rule_filter_and_validation(tmp_path):
    before = tmp_path / "v1.txt"
    after = tmp_path / "v2.txt"
    before.write_text(CLEAN_LEASE, encoding="utf-8")
    after.write_text(HOSTILE_LEASE, encoding="utf-8")
    runner = CliRunner()

    filtered = runner.invoke(
        compare,
        [
            str(before), str(after),
            "--statute-only", "--jurisdiction", "us-ca", "--contract-type", "lease",
            "--rule", "us_ca_deposit_refundability", "--json",
        ],
    )
    assert filtered.exit_code == 0, filtered.output
    payload = json.loads(filtered.stdout)
    assert payload["summary"]["rules"] == 1
    assert [item["rule_id"] for item in payload["changes"]] == ["us_ca_deposit_refundability"]

    unknown = runner.invoke(
        compare,
        [str(before), str(after), "--statute-only", "--rule", "no_such_rule"],
    )
    assert unknown.exit_code == 2
    assert "unknown rule ID(s): no_such_rule" in unknown.output

    inapplicable = runner.invoke(
        compare,
        [
            str(before), str(after),
            "--statute-only", "--jurisdiction", "cn", "--contract-type", "lease",
            "--rule", "us_ca_deposit_refundability",
        ],
    )
    assert inapplicable.exit_code == 2
    assert "matched no checks" in inapplicable.output

    without_flag = runner.invoke(compare, [str(before), str(after), "--jurisdiction", "us-ca"])
    assert without_flag.exit_code == 2
    assert "require --statute-only" in without_flag.output

    with_model = runner.invoke(
        compare,
        [str(before), str(after), "--statute-only", "--model", "some/model"],
    )
    assert with_model.exit_code == 2
    assert "cannot be used with --statute-only" in with_model.output


def test_compare_cli_statute_only_exports_each_format(tmp_path):
    before = tmp_path / "v1.txt"
    after = tmp_path / "v2.txt"
    before.write_text(CLEAN_LEASE, encoding="utf-8")
    after.write_text(HOSTILE_LEASE, encoding="utf-8")
    runner = CliRunner()

    md = tmp_path / "out" / "statute-diff.md"
    result = runner.invoke(
        compare,
        [
            str(before), str(after), "--statute-only", "--jurisdiction", "us-ca",
            "--contract-type", "lease", "-o", str(md),
        ],
    )
    assert result.exit_code == 0, result.output
    markdown = md.read_text(encoding="utf-8")
    assert "# ContractGuard Statute Comparison" in markdown
    assert "## Regressions" in markdown
    assert "us_ca_deposit_refundability" in markdown
    assert "not legal advice" in markdown.lower()

    html = tmp_path / "out" / "statute-diff.html"
    assert runner.invoke(
        compare,
        [
            str(before), str(after), "--statute-only", "--jurisdiction", "us-ca",
            "--contract-type", "lease", "-o", str(html),
        ],
    ).exit_code == 0
    html_text = html.read_text(encoding="utf-8")
    assert "<title>ContractGuard Statute Comparison</title>" in html_text
    assert "Security deposit refundability" in html_text
    assert "https://" in html_text
    assert "not legal advice" in html_text.lower()

    as_json = tmp_path / "out" / "statute-diff.json"
    assert runner.invoke(
        compare,
        [
            str(before), str(after), "--statute-only", "--jurisdiction", "us-ca",
            "--contract-type", "lease", "-o", str(as_json),
        ],
    ).exit_code == 0
    payload = json.loads(as_json.read_text(encoding="utf-8"))
    assert payload["summary"]["regressions"] >= 1

    pdf = tmp_path / "out" / "statute-diff.pdf"
    result = runner.invoke(
        compare,
        [
            str(before), str(after), "--statute-only", "--jurisdiction", "us-ca",
            "--contract-type", "lease", "-o", str(pdf),
        ],
    )
    assert result.exit_code == 0, result.output
    assert pdf.read_bytes()[:5] == b"%PDF-"
    import pdfplumber

    with pdfplumber.open(str(pdf)) as doc:
        text = "\n".join(page.extract_text() or "" for page in doc.pages)
    assert "ContractGuard Statute Comparison" in text
    assert "Security deposit refundability" in text
    assert "not legal advice" in text.lower()


def test_compare_cli_statute_only_no_changes_message(tmp_path):
    before = tmp_path / "v1.txt"
    after = tmp_path / "v2.txt"
    before.write_text(CLEAN_LEASE, encoding="utf-8")
    after.write_text(CLEAN_LEASE, encoding="utf-8")

    result = CliRunner().invoke(
        compare,
        [
            str(before), str(after), "--statute-only", "--jurisdiction", "us-ca",
            "--contract-type", "lease", "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["changes"] == []
    assert payload["summary"]["unchanged"] == payload["summary"]["rules"]
    assert payload["summary"]["rules"] > 0


def test_statute_comparison_html_escapes_contract_text():
    before = _report("v1.txt", _check("r1", StatuteStatus.OK, detail="safe"))
    after = _report(
        "v2.txt",
        _check(
            "r1",
            StatuteStatus.VIOLATION,
            title="<script>alert(1)</script>",
            detail="<b>bad</b>",
            quote="<img src=x onerror=alert(1)>",
        ),
    )
    html_out = generate_statute_comparison_html(compare_checklists(before, after))

    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "<script>" not in html_out
    assert "&lt;b&gt;bad&lt;/b&gt;" in html_out
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_out
