"""Offline deterministic checks across a directory of contract files."""

from __future__ import annotations

import json

from click.testing import CliRunner

import contractguard.directory_check as directory_check
from contractguard.cli import check

CA_LEASE_BAD = (
    "RESIDENTIAL LEASE governed by the laws of the State of California. "
    "Monthly rent shall be $3,200.00. "
    "Tenant shall pay a security deposit of $6,400.00, non-refundable."
)
CA_LEASE_SAFE = (
    "RESIDENTIAL LEASE governed by the laws of the State of California. "
    "Monthly rent shall be $2,000.00. Security deposit is $2,000.00."
)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_directory_check_json_summarizes_violations_and_ignores_other_files(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    _write(contracts / "nested" / "bad.txt", CA_LEASE_BAD)
    _write(contracts / "notes.png", "not a contract")

    result = CliRunner().invoke(
        check,
        [str(contracts), "--json", "--contract-type", "lease", "--jurisdiction", "us-ca"],
    )

    assert result.exit_code == 0, result.output
    assert result.exception is None
    payload = json.loads(result.stdout)
    assert payload["root"] == contracts.name
    assert payload["contract_type"] == "lease"
    assert payload["jurisdiction"] == "us-ca"
    assert [item["file"] for item in payload["results"]] == ["nested/bad.txt", "safe.txt"]
    assert payload["errors"] == []
    bad = payload["results"][0]
    assert {check["rule_id"]: check["status"] for check in bad["statute_checks"]}[
        "us_ca_security_deposit_cap"
    ] == "violation"
    assert payload["summary"]["files"] == 2
    assert payload["summary"]["processed"] == 2
    assert payload["summary"]["errors"] == 0
    assert payload["summary"]["files_with_violations"] == 1
    assert payload["summary"]["violations"] >= 2
    assert payload["summary"]["ok"] >= 1


def test_directory_check_fail_on_violation_gates_ci(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "bad.txt", CA_LEASE_BAD)
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    runner = CliRunner()

    failing = runner.invoke(
        check,
        [
            str(contracts),
            "--contract-type", "lease",
            "--jurisdiction", "us-ca",
            "--fail-on-violation",
        ],
    )
    assert failing.exit_code == 1
    assert "bad.txt" in failing.output
    assert "violation" in failing.output.lower()

    safe_dir = tmp_path / "safe"
    _write(safe_dir / "safe.txt", CA_LEASE_SAFE)
    passing = runner.invoke(
        check,
        [
            str(safe_dir),
            "--contract-type", "lease",
            "--jurisdiction", "us-ca",
            "--fail-on-violation",
        ],
    )
    assert passing.exit_code == 0, passing.output


def test_directory_check_isolates_parse_errors_and_exits_nonzero(tmp_path, monkeypatch):
    contracts = tmp_path / "contracts"
    _write(contracts / "good.txt", CA_LEASE_SAFE)
    _write(contracts / "broken.pdf", "not really a pdf")
    real_extract = directory_check.extract_text

    def fake_extract(path):
        if path.name == "broken.pdf":
            raise ValueError("cannot read PDF")
        return real_extract(path)

    monkeypatch.setattr(directory_check, "extract_text", fake_extract)

    result = CliRunner().invoke(
        check,
        [str(contracts), "--json", "--contract-type", "lease", "--jurisdiction", "us-ca"],
    )

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert [item["file"] for item in payload["results"]] == ["good.txt"]
    assert payload["errors"] == [{"file": "broken.pdf", "error": "cannot read PDF"}]
    assert payload["summary"]["files"] == 2
    assert payload["summary"]["processed"] == 1
    assert payload["summary"]["errors"] == 1


def test_directory_check_empty_directory_reports_zeroes(tmp_path):
    contracts = tmp_path / "empty"
    contracts.mkdir()

    json_result = CliRunner().invoke(check, [str(contracts), "--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.stdout)
    assert payload["results"] == []
    assert payload["errors"] == []
    assert payload["summary"] == {
        "files": 0,
        "processed": 0,
        "errors": 0,
        "checks": 0,
        "violations": 0,
        "ok": 0,
        "unknown": 0,
        "files_with_violations": 0,
    }

    text_result = CliRunner().invoke(check, [str(contracts)])
    assert text_result.exit_code == 0, text_result.output
    assert "No supported contract files found" in text_result.output


def test_directory_check_output_dir_mirrors_relative_paths_and_rejects_output(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    _write(contracts / "nested" / "bad.txt", CA_LEASE_BAD)
    _write(contracts / "nested" / "safe.txt", CA_LEASE_SAFE)
    out_dir = tmp_path / "reports"
    runner = CliRunner()

    result = runner.invoke(
        check,
        [
            str(contracts),
            "--contract-type", "lease",
            "--jurisdiction", "us-ca",
            "--output-dir", str(out_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    safe_report = out_dir / "safe.txt.md"
    bad_report = out_dir / "nested" / "bad.txt.md"
    nested_safe_report = out_dir / "nested" / "safe.txt.md"
    assert safe_report.exists() and bad_report.exists() and nested_safe_report.exists()
    assert "# ContractGuard Statute Check Report" in safe_report.read_text(encoding="utf-8")
    assert "Security deposit cap" in bad_report.read_text(encoding="utf-8")
    assert "Security deposit cap" in nested_safe_report.read_text(encoding="utf-8")

    single_rejected = runner.invoke(
        check,
        [str(contracts / "safe.txt"), "--output-dir", str(out_dir)],
    )
    assert single_rejected.exit_code == 2
    assert "use --output for a single file" in single_rejected.output


def test_directory_check_rejects_output_dir_overlapping_input(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    runner = CliRunner()

    for target in (contracts, contracts / "reports", tmp_path):
        result = runner.invoke(
            check,
            [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
             "--output-dir", str(target)],
        )
        assert result.exit_code == 2
        assert "must be outside the input directory" in result.output

    # the source contract was never overwritten
    assert (contracts / "safe.txt").read_text(encoding="utf-8") == CA_LEASE_SAFE


def test_directory_check_output_dir_keeps_same_stem_different_extensions_apart(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "lease.md", CA_LEASE_SAFE)
    _write(contracts / "lease.txt", CA_LEASE_BAD)
    out_dir = tmp_path / "reports"

    result = CliRunner().invoke(
        check,
        [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
         "--output-dir", str(out_dir)],
    )

    assert result.exit_code == 0, result.output
    assert (out_dir / "lease.md.md").exists()
    assert (out_dir / "lease.txt.md").exists()
    assert "Security deposit cap" in (out_dir / "lease.txt.md").read_text(encoding="utf-8")


def test_directory_check_isolates_rule_failures_and_reports_valid_json(tmp_path, monkeypatch):
    contracts = tmp_path / "contracts"
    _write(contracts / "good.txt", CA_LEASE_SAFE)
    _write(contracts / "explode.txt", "EXPLODE")
    real_run = directory_check.run_checklist

    def fake_run(text, *args, **kwargs):
        if text == "EXPLODE":
            raise RuntimeError("rule boom")
        return real_run(text, *args, **kwargs)

    monkeypatch.setattr(directory_check, "run_checklist", fake_run)

    result = CliRunner().invoke(
        check,
        [str(contracts), "--json", "--contract-type", "lease", "--jurisdiction", "us-ca"],
    )

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert [item["file"] for item in payload["results"]] == ["good.txt"]
    assert payload["errors"] == [{"file": "explode.txt", "error": "rule boom"}]
    assert payload["summary"]["processed"] == 1
    assert payload["summary"]["errors"] == 1


def test_single_file_json_shape_is_unchanged(tmp_path):
    contract = tmp_path / "lease.txt"
    _write(contract, CA_LEASE_BAD)

    result = CliRunner().invoke(
        check,
        [str(contract), "--json", "--contract-type", "lease", "--jurisdiction", "us-ca"],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["file"] == "lease.txt"
    assert payload["contract_type"] == "lease"
    assert payload["jurisdiction"] == "us-ca"
    assert set(payload) == {"file", "contract_type", "jurisdiction", "statute_checks"}


def test_directory_check_output_writes_combined_reports(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    _write(contracts / "nested" / "bad.txt", CA_LEASE_BAD)
    runner = CliRunner()

    md = tmp_path / "reports" / "summary.md"
    result = runner.invoke(
        check,
        [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
         "--output", str(md)],
    )
    assert result.exit_code == 0, result.output
    text = md.read_text(encoding="utf-8")
    assert "# ContractGuard Directory Statute Check Report" in text
    assert "## Summary" in text
    assert "## safe.txt" in text and "## nested/bad.txt" in text
    assert "Security deposit cap" in text
    assert "not legal advice" in text.lower()
    assert "Report saved to" in result.output

    page_path = tmp_path / "reports" / "summary.html"
    result = runner.invoke(
        check,
        [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
         "--output", str(page_path)],
    )
    assert result.exit_code == 0, result.output
    page = page_path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in page
    assert "ContractGuard Directory Statute Check Report" in page
    assert "nested/bad.txt" in page
    assert "Security deposit cap" in page
    assert "<script" not in page.lower()
    assert "not legal advice" in page.lower()

    out_json = tmp_path / "reports" / "summary.json"
    result = runner.invoke(
        check,
        [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
         "--output", str(out_json)],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["summary"]["processed"] == 2
    assert payload["summary"]["files_with_violations"] == 1
    assert [item["file"] for item in payload["results"]] == ["nested/bad.txt", "safe.txt"]


def test_directory_check_output_rejects_unsafe_targets(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    runner = CliRunner()

    inside = contracts / "summary.md"
    result = runner.invoke(check, [str(contracts), "--output", str(inside)])
    assert result.exit_code == 2
    assert "--output must be outside the input directory" in result.output
    assert not inside.exists()

    both = runner.invoke(
        check,
        [str(contracts), "--output", str(tmp_path / "a.md"),
         "--output-dir", str(tmp_path / "out")],
    )
    assert both.exit_code == 2
    assert "use either --output or --output-dir" in both.output


def test_directory_check_output_writes_combined_pdf(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    _write(contracts / "nested" / "bad.txt", CA_LEASE_BAD)
    pdf = tmp_path / "reports" / "summary.pdf"

    result = CliRunner().invoke(
        check,
        [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
         "--output", str(pdf)],
    )

    assert result.exit_code == 0, result.output
    assert pdf.read_bytes()[:5] == b"%PDF-"
    import pdfplumber

    with pdfplumber.open(str(pdf)) as doc:
        text = "\n".join(page.extract_text() or "" for page in doc.pages)
    assert "ContractGuard Directory Statute Check Report" in text
    assert "Files: 2 (2 processed, 0 error(s))" in text
    assert "nested/bad.txt" in text
    assert "Security deposit cap" in text
    assert "VIOLATION" in text
    assert "not legal advice" in text.lower()


def test_directory_check_output_escapes_errors_in_combined_reports(tmp_path, monkeypatch):
    contracts = tmp_path / "contracts"
    _write(contracts / "good.txt", CA_LEASE_SAFE)
    _write(contracts / "evil&co.txt", "x")

    def fake_extract(path):
        if path.name.startswith("evil"):
            raise ValueError("<script>boom</script>")
        return CA_LEASE_SAFE

    monkeypatch.setattr(directory_check, "extract_text", fake_extract)
    runner = CliRunner()

    page_path = tmp_path / "summary.html"
    result = runner.invoke(
        check,
        [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
         "--output", str(page_path)],
    )
    assert result.exit_code == 1
    page = page_path.read_text(encoding="utf-8")
    assert "evil&amp;co.txt" in page
    assert "&lt;script&gt;boom&lt;/script&gt;" in page
    assert "<script>boom" not in page

    md = tmp_path / "summary.md"
    result = runner.invoke(
        check,
        [str(contracts), "--contract-type", "lease", "--jurisdiction", "us-ca",
         "--output", str(md)],
    )
    assert result.exit_code == 1
    text = md.read_text(encoding="utf-8")
    assert "## Errors" in text
    assert "evil&co.txt" in text
    assert "<script>boom</script>" in text


def test_directory_check_rule_filter_applies_to_every_file(tmp_path):
    contracts = tmp_path / "contracts"
    _write(contracts / "safe.txt", CA_LEASE_SAFE)
    _write(contracts / "nested" / "bad.txt", CA_LEASE_BAD)

    result = CliRunner().invoke(
        check,
        [
            str(contracts),
            "--json",
            "--contract-type", "lease",
            "--jurisdiction", "us-ca",
            "--rule", "us_ca_security_deposit_cap",
        ],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["summary"]["checks"] == 2
    checks = {
        item["file"]: [check["rule_id"] for check in item["statute_checks"]]
        for item in payload["results"]
    }
    assert checks == {
        "safe.txt": ["us_ca_security_deposit_cap"],
        "nested/bad.txt": ["us_ca_security_deposit_cap"],
    }

    no_match = CliRunner().invoke(
        check,
        [
            str(contracts),
            "--contract-type", "lease",
            "--jurisdiction", "cn",
            "--rule", "us_ca_security_deposit_cap",
        ],
    )
    assert no_match.exit_code == 2
    assert "matched no checks" in no_match.output
