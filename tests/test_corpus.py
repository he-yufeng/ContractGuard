"""The release-corpus gate: full-length sample contracts must keep their pinned verdicts."""

from __future__ import annotations

import json
import shutil

from click.testing import CliRunner

from contractguard.cli import main
from contractguard.corpus import CORPUS_DIR, load_corpus, run_corpus


def test_corpus_has_no_mismatches():
    report = run_corpus()
    details = "\n".join(
        f"  {m.case}: {m.rule_id} expected {m.expected.name} got {m.actual.name}" for m in report.mismatches
    )
    assert report.ok, f"corpus regressions:\n{details}"


def test_every_corpus_case_covers_multiple_rules():
    # a corpus case that pins one rule is a snippet test wearing a trench coat
    for case in load_corpus():
        assert len(case.expect) >= 3, f"{case.name} pins {len(case.expect)} rules"


def test_corpus_cli_reports_json_and_text_success():
    runner = CliRunner()
    as_json = runner.invoke(main, ["corpus", "--json"])
    assert as_json.exit_code == 0, as_json.output
    payload = json.loads(as_json.output)
    assert payload["ok"] is True
    assert payload["cases"] == len(load_corpus())
    assert payload["checks"] > payload["cases"]
    assert payload["mismatches"] == []

    as_text = runner.invoke(main, ["corpus"])
    assert as_text.exit_code == 0, as_text.output
    assert "Corpus OK:" in as_text.output and "0 mismatches" in as_text.output


def test_corpus_cli_reports_mismatch_with_exit_one(tmp_path):
    source = sorted(CORPUS_DIR.glob("*.json"))[0]
    shutil.copy(source, tmp_path / source.name)
    shutil.copy(source.with_suffix(".txt"), tmp_path / source.with_suffix(".txt").name)
    meta_path = tmp_path / source.name
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    rule_id, status = next(iter(meta["expect"].items()))
    flipped = "OK" if status == "VIOLATION" else "VIOLATION"
    meta["expect"][rule_id] = flipped
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    runner = CliRunner()
    as_json = runner.invoke(main, ["corpus", "--path", str(tmp_path), "--json"])
    assert as_json.exit_code == 1
    payload = json.loads(as_json.output)
    assert payload["ok"] is False
    assert payload["mismatches"] == [
        {
            "case": source.stem,
            "rule_id": rule_id,
            "expected": flipped,
            "actual": status,
        }
    ]

    as_text = runner.invoke(main, ["corpus", "--path", str(tmp_path)])
    assert as_text.exit_code == 1
    assert f"{source.stem}: {rule_id}" in as_text.output


def test_corpus_cli_missing_pair_exits_two(tmp_path):
    source = sorted(CORPUS_DIR.glob("*.json"))[0]
    shutil.copy(source, tmp_path / source.name)
    result = CliRunner().invoke(main, ["corpus", "--path", str(tmp_path), "--json"])
    assert result.exit_code == 2
    payload = json.loads(result.output)
    assert payload["ok"] is False and "has no matching .txt" in payload["error"]
