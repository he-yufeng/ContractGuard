"""Offline deterministic statute checks through the ``contractguard check`` command."""

from __future__ import annotations

import json

from click.testing import CliRunner

from contractguard.cli import check

CA_LEASE = (
    "RESIDENTIAL LEASE governed by the laws of the State of California. "
    "Monthly rent shall be $3,200.00. "
    "Tenant shall pay a security deposit of $6,400.00, non-refundable."
)


def test_check_runs_without_an_llm_and_emits_structured_json(tmp_path, monkeypatch):
    contract = tmp_path / "lease.txt"
    contract.write_text(CA_LEASE, encoding="utf-8")
    monkeypatch.setattr(
        "contractguard.analyzer.analyze_contract",
        lambda **_: (_ for _ in ()).throw(AssertionError("check must not call the LLM")),
        raising=True,
    )

    result = CliRunner().invoke(check, [str(contract), "--json"])

    assert result.exit_code == 0, result.output
    assert result.exception is None
    payload = json.loads(result.stdout)
    assert payload["file"] == "lease.txt"
    assert payload["jurisdiction"] == "auto"
    assert payload["contract_type"] == "unknown"
    by_id = {item["rule_id"]: item for item in payload["statute_checks"]}
    assert by_id["us_ca_security_deposit_cap"]["status"] == "violation"
    assert by_id["us_ca_deposit_refundability"]["status"] == "violation"


def test_check_fail_on_violation_sets_exit_code(tmp_path):
    contract = tmp_path / "lease.txt"
    contract.write_text(CA_LEASE, encoding="utf-8")

    failing = CliRunner().invoke(check, [str(contract), "--fail-on-violation"])
    assert failing.exit_code == 1
    assert "STATUTE CHECKS" in failing.output
    assert "VIOLATION" in failing.output or "violation" in failing.output

    safe = tmp_path / "safe.txt"
    safe.write_text("Monthly rent shall be $2,000.00. Security deposit is $2,000.00.", encoding="utf-8")
    passing = CliRunner().invoke(
        check,
        [str(safe), "--contract-type", "lease", "--jurisdiction", "us-ca", "--fail-on-violation"],
    )
    assert passing.exit_code == 0, passing.output


def test_check_forwards_explicit_contract_type_and_jurisdiction(tmp_path):
    contract = tmp_path / "probation.txt"
    contract.write_text("劳动合同期限三年，试用期八个月，月工资一万元。", encoding="utf-8")

    result = CliRunner().invoke(
        check,
        [str(contract), "--json", "--contract-type", "employment", "--jurisdiction", "cn"],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["contract_type"] == "employment"
    assert payload["jurisdiction"] == "cn"
    by_id = {item["rule_id"]: item for item in payload["statute_checks"]}
    assert by_id["cn_probation_duration_cap"]["status"] == "violation"


def test_check_exports_markdown_html_and_json(tmp_path):
    contract = tmp_path / "lease.txt"
    contract.write_text(CA_LEASE, encoding="utf-8")
    runner = CliRunner()

    md = tmp_path / "out" / "check.md"
    assert runner.invoke(check, [str(contract), "-o", str(md)]).exit_code == 0
    md_text = md.read_text(encoding="utf-8")
    assert "Security deposit cap" in md_text
    assert "not legal advice" in md_text.lower()

    html = tmp_path / "out" / "check.html"
    assert runner.invoke(check, [str(contract), "-o", str(html)]).exit_code == 0
    html_text = html.read_text(encoding="utf-8")
    assert "Security deposit cap" in html_text
    assert "https://" in html_text
    assert "not legal advice" in html_text.lower()

    as_json = tmp_path / "out" / "check.json"
    assert runner.invoke(check, [str(contract), "-o", str(as_json)]).exit_code == 0
    payload = json.loads(as_json.read_text(encoding="utf-8"))
    assert payload["file"] == "lease.txt"
    assert payload["statute_checks"]

    pdf = tmp_path / "out" / "check.pdf"
    result = runner.invoke(check, [str(contract), "-o", str(pdf)])
    assert result.exit_code == 0, result.output
    assert pdf.read_bytes()[:5] == b"%PDF-"
    import pdfplumber

    with pdfplumber.open(str(pdf)) as doc:
        text = "\n".join(page.extract_text() or "" for page in doc.pages)
    assert "ContractGuard Statute Check Report" in text
    assert "lease.txt" in text
    assert "Security deposit cap" in text
    assert "VIOLATION" in text
    assert "not legal advice" in text.lower()


def test_check_terminal_output_reports_counts_and_file(tmp_path):
    contract = tmp_path / "lease.txt"
    contract.write_text(CA_LEASE, encoding="utf-8")

    result = CliRunner().invoke(check, [str(contract), "--lang", "zh"])

    assert result.exit_code == 0, result.output
    assert "lease.txt" in result.output
    assert "STATUTE CHECKS" in result.output


def test_check_rule_filter_runs_only_requested_rules(tmp_path):
    contract = tmp_path / "lease.txt"
    contract.write_text(CA_LEASE, encoding="utf-8")
    runner = CliRunner()

    result = runner.invoke(
        check,
        [
            str(contract),
            "--json",
            "--rule", "us_ca_security_deposit_cap",
            "--rule", "us_ca_deposit_refundability",
        ],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert [item["rule_id"] for item in payload["statute_checks"]] == [
        "us_ca_security_deposit_cap",
        "us_ca_deposit_refundability",
    ]
    assert all(item["status"] == "violation" for item in payload["statute_checks"])


def test_check_rule_filter_rejects_unknown_or_inapplicable_rules(tmp_path):
    contract = tmp_path / "lease.txt"
    contract.write_text(CA_LEASE, encoding="utf-8")
    runner = CliRunner()

    unknown = runner.invoke(check, [str(contract), "--rule", "no_such_rule"])
    assert unknown.exit_code == 2
    assert "unknown rule ID(s): no_such_rule" in unknown.output
    assert "available:" in unknown.output

    inapplicable = runner.invoke(
        check,
        [
            str(contract),
            "--jurisdiction", "cn",
            "--contract-type", "lease",
            "--rule", "us_ca_security_deposit_cap",
        ],
    )
    assert inapplicable.exit_code == 2
    assert "matched no checks" in inapplicable.output

    from contractguard.checklist import known_rule_ids

    assert "us_ca_security_deposit_cap" in known_rule_ids()
    assert "cn_probation_duration_cap" in known_rule_ids()
