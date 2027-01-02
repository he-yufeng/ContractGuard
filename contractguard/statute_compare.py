"""Deterministic statute-check comparison between two contract versions."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from contractguard.models import ChecklistReport, StatuteCheck, StatuteStatus

_CHANGE_ORDER = ("regression", "resolved", "changed", "added", "dropped")


@dataclass
class StatuteChange:
    """One rule whose presence or status differs between the two versions."""

    rule_id: str
    kind: str
    before: StatuteCheck | None
    after: StatuteCheck | None

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "change": self.kind,
            "before": self.before.model_dump(mode="json") if self.before else None,
            "after": self.after.model_dump(mode="json") if self.after else None,
        }


@dataclass
class StatuteComparison:
    """Diff of deterministic statute checks for an earlier and a later version."""

    before_file: str
    after_file: str
    contract_type: str
    jurisdiction: str
    changes: list[StatuteChange] = field(default_factory=list)
    rule_count: int = 0

    def summary(self) -> dict[str, int]:
        counts = {kind: 0 for kind in _CHANGE_ORDER}
        for change in self.changes:
            counts[change.kind] += 1
        return {
            "rules": self.rule_count,
            "regressions": counts["regression"],
            "resolved": counts["resolved"],
            "changed": counts["changed"],
            "added": counts["added"],
            "dropped": counts["dropped"],
            "unchanged": max(self.rule_count - len(self.changes), 0),
        }

    @property
    def has_regressions(self) -> bool:
        return any(change.kind == "regression" for change in self.changes)

    def to_dict(self) -> dict:
        return {
            "before_file": self.before_file,
            "after_file": self.after_file,
            "contract_type": self.contract_type,
            "jurisdiction": self.jurisdiction,
            "summary": self.summary(),
            "changes": [change.to_dict() for change in self.changes],
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def _classify(before: StatuteCheck | None, after: StatuteCheck | None) -> str | None:
    if before is None and after is not None:
        return "added"
    if after is None and before is not None:
        return "dropped"
    if before is None or after is None:
        return None
    if before.status == after.status:
        return None
    if before.status != StatuteStatus.VIOLATION and after.status == StatuteStatus.VIOLATION:
        return "regression"
    if before.status == StatuteStatus.VIOLATION and after.status != StatuteStatus.VIOLATION:
        return "resolved"
    return "changed"


def compare_checklists(before: ChecklistReport, after: ChecklistReport) -> StatuteComparison:
    """Compare two checklist reports by ``rule_id`` without any LLM judgment."""
    before_by_id = {check.rule_id: check for check in before.statute_checks}
    after_by_id = {check.rule_id: check for check in after.statute_checks}
    rule_ids = sorted(set(before_by_id) | set(after_by_id))
    changes: list[StatuteChange] = []
    for rule_id in rule_ids:
        before_check = before_by_id.get(rule_id)
        after_check = after_by_id.get(rule_id)
        kind = _classify(before_check, after_check)
        if kind is None:
            continue
        changes.append(
            StatuteChange(
                rule_id=rule_id,
                kind=kind,
                before=before_check,
                after=after_check,
            )
        )
    changes.sort(key=lambda change: (_CHANGE_ORDER.index(change.kind), change.rule_id))
    return StatuteComparison(
        before_file=before.file,
        after_file=after.file,
        contract_type=before.contract_type,
        jurisdiction=before.jurisdiction,
        changes=changes,
        rule_count=len(rule_ids),
    )
