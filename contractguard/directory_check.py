"""Deterministic statute checks over a directory of contract files."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from contractguard.batch import discover_contracts
from contractguard.checklist import run_checklist
from contractguard.models import ChecklistReport
from contractguard.parser import extract_text


@dataclass
class DirectoryCheckReport:
    """Combined deterministic report for every supported file under one directory."""

    root: str
    contract_type: str
    jurisdiction: str
    results: list[ChecklistReport] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        checks = [check for report in self.results for check in report.statute_checks]
        return {
            "files": len(self.results) + len(self.errors),
            "processed": len(self.results),
            "errors": len(self.errors),
            "checks": len(checks),
            "violations": sum(1 for check in checks if check.status.value == "violation"),
            "ok": sum(1 for check in checks if check.status.value == "ok"),
            "unknown": sum(1 for check in checks if check.status.value == "unknown"),
            "files_with_violations": sum(
                1
                for report in self.results
                if any(check.status.value == "violation" for check in report.statute_checks)
            ),
        }

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "contract_type": self.contract_type,
            "jurisdiction": self.jurisdiction,
            "results": [report.model_dump(mode="json") for report in self.results],
            "errors": self.errors,
            "summary": self.summary(),
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def check_directory(
    path: str | Path,
    contract_type: str = "unknown",
    lang: str = "en",
    jurisdiction: str = "auto",
    only_rules: frozenset[str] | None = None,
) -> DirectoryCheckReport:
    """Run the same deterministic checks over every supported file under ``path``.

    One unreadable file is recorded in ``errors`` and does not abort the rest.
    Relative POSIX paths keep nested files distinct in JSON and output mirrors.
    """
    root = Path(path)
    if not root.is_dir():
        raise ValueError(f"Not a directory: {root}")
    report = DirectoryCheckReport(
        root=root.name or str(root),
        contract_type=contract_type,
        jurisdiction=jurisdiction,
    )
    for file_path in discover_contracts(root):
        relative = file_path.relative_to(root).as_posix()
        try:
            text = extract_text(file_path)
            checks = run_checklist(
                text, contract_type, lang, jurisdiction=jurisdiction, only_rules=only_rules
            )
            item = ChecklistReport(
                file=relative,
                contract_type=contract_type,
                jurisdiction=jurisdiction,
                statute_checks=checks,
            )
        except Exception as exc:  # noqa: BLE001 - per-file isolation is intentional
            report.errors.append({"file": relative, "error": str(exc)})
            continue
        report.results.append(item)
    return report
