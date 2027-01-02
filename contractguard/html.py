"""Self-contained HTML report export for ContractGuard analyses."""

from __future__ import annotations

import html

from contractguard.compare import ContractComparison
from contractguard.directory_check import DirectoryCheckReport
from contractguard.disclaimers import DISCLAIMER, SCOPE_NOTE
from contractguard.models import AnalysisResult, ChecklistReport, Issue, Protection, StatuteCheck
from contractguard.references import reference_for
from contractguard.statute_compare import StatuteChange, StatuteComparison

_GRADE_HEX = {
    "A+": "#16a34a",
    "A": "#16a34a",
    "B+": "#4d7c0f",
    "B": "#ca8a04",
    "C+": "#ca8a04",
    "C": "#ea580c",
    "D": "#dc2626",
    "F": "#b91c1c",
}

_CSS = """
body { font-family: -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
       margin: 0; background: #f8fafc; color: #0f172a; }
.page { max-width: 760px; margin: 0 auto; padding: 32px 20px 48px; }
.header { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px;
          padding: 24px 28px; margin-bottom: 24px; }
.header h1 { font-size: 22px; margin: 0 0 8px; }
.meta { color: #475569; font-size: 14px; margin: 2px 0; }
.grade { display: inline-block; font-weight: 700; font-size: 15px; color: #fff;
         border-radius: 999px; padding: 4px 14px; margin-top: 10px; }
.scorebar { height: 8px; border-radius: 999px; background: #e2e8f0; margin-top: 12px; }
.scorefill { height: 8px; border-radius: 999px; }
h2 { font-size: 17px; margin: 28px 0 12px; }
.card { background: #fff; border: 1px solid #e2e8f0; border-left: 4px solid #94a3b8;
        border-radius: 8px; padding: 16px 20px; margin: 12px 0; }
.card h3 { font-size: 15px; margin: 0 0 8px; }
.card.red { border-left-color: #dc2626; }
.card.yellow { border-left-color: #ca8a04; }
.card.green { border-left-color: #16a34a; }
.clause { font-size: 12px; color: #64748b; text-transform: uppercase; letter-spacing: .04em; }
.quote { background: #f1f5f9; border-radius: 6px; padding: 10px 14px; font-size: 14px;
         font-style: italic; color: #334155; margin: 10px 0; }
.redline { background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 6px;
           padding: 10px 14px; font-size: 14px; color: #14532d; margin: 10px 0; }
.label { font-weight: 600; font-size: 14px; }
.terms li, .missing li { margin: 6px 0; }
.footer { margin-top: 36px; color: #94a3b8; font-size: 12px; text-align: center; }
"""


def _esc(text: object) -> str:
    """Escape user/contract text for safe inline HTML."""
    return html.escape(str(text), quote=True)


def _basis_html(check: StatuteCheck) -> str:
    ref = reference_for(check.rule_id)
    text = _esc(check.basis)
    if not ref:
        return text
    return f'<a href="{_esc(ref)}" target="_blank" rel="noopener">{text}</a>'


def _issue_card(issue: Issue, kind: str, lang: str = "en") -> str:
    redline_label = "建议改写：" if lang == "zh" else "Suggested rewrite:"
    redline = (
        f'<div class="redline"><span class="label">{redline_label}</span> {_esc(issue.redline)}</div>'
        if issue.redline
        else ""
    )
    return f"""
    <div class="card {kind}">
      <h3>{_esc(issue.title)}</h3>
      <div class="clause">{_esc(issue.clause)}</div>
      <div class="quote">{_esc(issue.quote)}</div>
      <p>{_esc(issue.explanation)}</p>
      <p><span class="label">Suggestion:</span> {_esc(issue.suggestion)}</p>
      {redline}
    </div>"""


def _protection_card(protection: Protection) -> str:
    return f"""
    <div class="card green">
      <h3>{_esc(protection.title)}</h3>
      <div class="clause">{_esc(protection.clause)}</div>
      <p>{_esc(protection.explanation)}</p>
    </div>"""


_STATUTE_CARD_CLASS = {"violation": "red", "ok": "green", "unknown": ""}
_STATUTE_LABEL = {"violation": "VIOLATION", "ok": "OK", "unknown": "UNKNOWN"}


def _statute_card(check: StatuteCheck) -> str:
    status = check.status.value
    quote = f'<div class="quote">{_esc(check.quote)}</div>' if check.quote and status == "violation" else ""
    return f"""
    <div class="card {_STATUTE_CARD_CLASS[status]}">
      <h3>{_esc(check.title)}</h3>
      <div class="clause">{_basis_html(check)} · {_STATUTE_LABEL[status]}</div>
      {quote}
      <p>{_esc(check.detail)}</p>
    </div>"""


def generate_html_report(result: AnalysisResult, lang: str = "en") -> str:
    """Render a self-contained HTML report (inline CSS, no external resources)."""
    grade_color = _GRADE_HEX.get(result.fairness_grade, "#475569")
    score = max(0, min(100, result.fairness_score))

    key_terms = "".join(f"<li>{_esc(t)}</li>" for t in result.key_terms)
    red_cards = "".join(_issue_card(i, "red", lang) for i in result.red_flags)
    warn_cards = "".join(_issue_card(i, "yellow", lang) for i in result.warnings)
    good_cards = "".join(_protection_card(p) for p in result.good_clauses)
    statute_cards = "".join(_statute_card(c) for c in result.statute_checks)
    missing = "".join(f"<li>{_esc(m)}</li>" for m in result.missing_protections)
    disclaimer = _esc(DISCLAIMER["zh" if lang == "zh" else "en"])
    scope_note = _esc(SCOPE_NOTE["zh" if lang == "zh" else "en"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ContractGuard Report — {_esc(result.contract_type.value.replace("_", " ").title())}</title>
<style>{_CSS}</style>
</head>
<body>
<div class="page">
  <div class="header">
    <h1>ContractGuard Analysis Report</h1>
    <div class="meta">Contract type: {_esc(result.contract_type.value.replace("_", " ").title())}</div>
    <div class="meta">Parties: {_esc(", ".join(result.parties) or "—")}</div>
    <div class="grade" style="background:{grade_color}">{_esc(result.fairness_grade)} · {score}/100</div>
    <div class="scorebar"><div class="scorefill" style="width:{score}%;background:{grade_color}"></div></div>
  </div>

  <h2>Summary</h2>
  <p>{_esc(result.summary)}</p>

  {"<h2>Key Terms</h2><ul class='terms'>" + key_terms + "</ul>" if key_terms else ""}
  {"<h2>Red Flags</h2>" + red_cards if red_cards else ""}
  {"<h2>Warnings</h2>" + warn_cards if warn_cards else ""}
  {"<h2>Statute Checks</h2>" + statute_cards if statute_cards else ""}
  {"<h2>Good Clauses</h2>" + good_cards if good_cards else ""}
  {"<h2>Missing Protections</h2><ul class='missing'>" + missing + "</ul>" if missing else ""}

  <div class="footer">
    <p>{disclaimer}</p>
    <p>{scope_note}</p>
    <p>Generated by ContractGuard — never sign a bad contract again.</p>
  </div>
</div>
</body>
</html>
"""


def generate_checklist_html(report: ChecklistReport, lang: str = "en") -> str:
    """Render a self-contained HTML page for offline statute checks."""
    zh = lang == "zh"
    cards = "".join(_statute_card(c) for c in report.statute_checks)
    empty = "未运行适用的法条规则。" if zh else "No applicable statute rules ran."
    disclaimer = _esc(DISCLAIMER["zh" if zh else "en"])
    scope_note = _esc(SCOPE_NOTE["zh" if zh else "en"])
    return f"""<!DOCTYPE html>
<html lang="{'zh' if zh else 'en'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ContractGuard Statute Check Report</title>
<style>{_CSS}</style>
</head>
<body>
<div class="page">
  <div class="header">
    <h1>ContractGuard Statute Check Report</h1>
    <div class="meta">File: {_esc(report.file)}</div>
    <div class="meta">Contract type: {_esc(report.contract_type.replace("_", " ").title())}</div>
    <div class="meta">Jurisdiction: {_esc(report.jurisdiction)}</div>
  </div>
  <h2>Statute Checks</h2>
  {cards or f"<p>{_esc(empty)}</p>"}
  <div class="footer">
    <p>{disclaimer}</p>
    <p>{scope_note}</p>
    <p>Generated by ContractGuard.</p>
  </div>
</div>
</body>
</html>
"""


def generate_directory_checklist_html(
    report: DirectoryCheckReport, lang: str = "en"
) -> str:
    """Render one self-contained HTML report for a directory checklist run."""
    zh = lang == "zh"
    summary = report.summary()
    if zh:
        summary_items = [
            f"文件：{summary['files']}（已处理 {summary['processed']}，错误 {summary['errors']}）",
            f"检查：{summary['checks']}（违规 {summary['violations']}，合规 {summary['ok']}，"
            f"待定 {summary['unknown']}）",
            f"存在违规的文件：{summary['files_with_violations']}",
        ]
        empty_file = "未运行适用的法条规则。"
        empty_root = "未找到受支持的合同文件。"
        errors_heading = "错误"
    else:
        summary_items = [
            f"Files: {summary['files']} ({summary['processed']} processed, "
            f"{summary['errors']} error(s))",
            f"Checks: {summary['checks']} ({summary['violations']} violation(s), "
            f"{summary['ok']} ok, {summary['unknown']} unknown)",
            f"Files with violations: {summary['files_with_violations']}",
        ]
        empty_file = "No applicable statute rules ran."
        empty_root = "No supported contract files found."
        errors_heading = "Errors"
    summary_list = "".join(f"<li>{_esc(item)}</li>" for item in summary_items)
    sections: list[str] = []
    for item in report.results:
        cards = "".join(_statute_card(check) for check in item.statute_checks)
        sections.append(
            f"<h2>{_esc(item.file)}</h2>{cards or f'<p>{_esc(empty_file)}</p>'}"
        )
    if report.errors:
        error_items = "".join(
            f"<li><strong>{_esc(error['file'])}</strong>: {_esc(error['error'])}</li>"
            for error in report.errors
        )
        sections.append(f'<h2>{_esc(errors_heading)}</h2><ul class="terms">{error_items}</ul>')
    if not sections:
        sections.append(f"<p>{_esc(empty_root)}</p>")
    disclaimer = _esc(DISCLAIMER["zh" if zh else "en"])
    scope_note = _esc(SCOPE_NOTE["zh" if zh else "en"])
    return f"""<!DOCTYPE html>
<html lang="{'zh' if zh else 'en'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ContractGuard Directory Statute Check Report</title>
<style>{_CSS}</style>
</head>
<body>
<div class="page">
  <div class="header">
    <h1>ContractGuard Directory Statute Check Report</h1>
    <div class="meta">Directory: {_esc(report.root)}</div>
    <div class="meta">Contract type: {_esc(report.contract_type.replace("_", " ").title())}</div>
    <div class="meta">Jurisdiction: {_esc(report.jurisdiction)}</div>
    <ul class="terms">{summary_list}</ul>
  </div>
  {''.join(sections)}
  <div class="footer">
    <p>{disclaimer}</p>
    <p>{scope_note}</p>
    <p>Generated by ContractGuard.</p>
  </div>
</div>
</body>
</html>
"""


def generate_comparison_html(comparison: ContractComparison, lang: str = "en") -> str:
    """Render a self-contained HTML comparison report."""
    zh = lang == "zh"
    delta = comparison.score_delta
    delta_color = "#16a34a" if delta > 0 else "#dc2626" if delta < 0 else "#475569"
    before_color = _GRADE_HEX.get(comparison.grade_before, "#475569")
    after_color = _GRADE_HEX.get(comparison.grade_after, "#475569")
    sections = [
        (
            "已解决的严重问题" if zh else "Red Flags Resolved",
            comparison.resolved_red_flags,
            "green",
        ),
        (
            "新增严重问题" if zh else "New Red Flags",
            comparison.added_red_flags,
            "red",
        ),
        (
            "已解决的提醒" if zh else "Warnings Resolved",
            comparison.resolved_warnings,
            "green",
        ),
        (
            "新增提醒" if zh else "New Warnings",
            comparison.added_warnings,
            "yellow",
        ),
    ]
    body_sections = []
    for heading, issues, kind in sections:
        if not issues:
            continue
        cards = "".join(_issue_card(issue, kind, lang) for issue in issues)
        body_sections.append(f"<h2>{_esc(heading)}</h2>{cards}")
    if not body_sections:
        no_change = (
            "两个版本之间没有新增或解决的标记问题。"
            if zh
            else "No change in flagged issues between the two versions."
        )
        body_sections.append(f"<p>{_esc(no_change)}</p>")
    disclaimer = _esc(DISCLAIMER["zh" if zh else "en"])
    scope_note = _esc(SCOPE_NOTE["zh" if zh else "en"])
    before_badge = (
        f'<span class="grade" style="background:{before_color}">'
        f"{_esc(comparison.grade_before)} · {comparison.score_before}/100</span>"
    )
    after_badge = (
        f'<span class="grade" style="background:{after_color}">'
        f"{_esc(comparison.grade_after)} · {comparison.score_after}/100</span>"
    )

    return f"""<!DOCTYPE html>
<html lang="{'zh' if zh else 'en'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ContractGuard Contract Comparison</title>
<style>{_CSS}</style>
</head>
<body>
<div class="page">
  <div class="header">
    <h1>ContractGuard Contract Comparison</h1>
    <div class="meta">
      {before_badge}
      →
      {after_badge}
    </div>
    <div class="meta" style="color:{delta_color};font-weight:600">Score change: {delta:+d}</div>
  </div>
  {''.join(body_sections)}
  <div class="footer">
    <p>{disclaimer}</p>
    <p>{scope_note}</p>
    <p>Generated by ContractGuard — never sign a bad contract again.</p>
  </div>
</div>
</body>
</html>
"""


def _statute_status_label(status: str, lang: str) -> str:
    if lang == "zh":
        return {"violation": "违规", "ok": "合规", "unknown": "无法判断"}[status]
    return _STATUTE_LABEL[status]


def _statute_change_card(change: StatuteChange, lang: str) -> str:
    check = change.after or change.before
    before_label = _statute_status_label(change.before.status.value, lang) if change.before else "—"
    after_label = _statute_status_label(change.after.status.value, lang) if change.after else "—"
    kind_class = {"regression": "red", "resolved": "green", "changed": "yellow"}.get(change.kind, "")
    zh = lang == "zh"
    sides = []
    for label, item in (("之前" if zh else "Before", change.before),
                        ("之后" if zh else "After", change.after)):
        if item is None:
            continue
        quote = f'<div class="quote">{_esc(item.quote)}</div>' if item.quote else ""
        sides.append(f"<p><b>{label}:</b> {_esc(item.detail)}</p>{quote}")
    return f"""
    <div class="card {kind_class}">
      <h3>{_esc(check.title)} <span style="font-weight:400;color:#64748b">({_esc(change.rule_id)})</span></h3>
      <div class="clause">{_basis_html(check)} · {before_label} → {after_label}</div>
      {''.join(sides)}
    </div>"""


def generate_statute_comparison_html(comparison: StatuteComparison, lang: str = "en") -> str:
    """Render a self-contained HTML diff of deterministic statute checks."""
    zh = lang == "zh"
    summary = comparison.summary()
    section_labels = [
        ("regression", "新增违规" if zh else "Regressions"),
        ("resolved", "已解决" if zh else "Resolved"),
        ("changed", "判定变化" if zh else "Changed"),
        ("added", "新增检查" if zh else "Added checks"),
        ("dropped", "不再适用" if zh else "Dropped checks"),
    ]
    body_sections = []
    for kind, heading in section_labels:
        changes = [change for change in comparison.changes if change.kind == kind]
        if not changes:
            continue
        cards = "".join(_statute_change_card(change, lang) for change in changes)
        body_sections.append(f"<h2>{_esc(heading)}</h2>{cards}")
    if not body_sections:
        no_change = (
            "两个版本之间的法条核查结论没有变化。"
            if zh
            else "No statute-check status changed between the two versions."
        )
        body_sections.append(f"<p>{_esc(no_change)}</p>")
    summary_parts = [
        f"{'规则' if zh else 'Rules'}: {summary['rules']}",
        f"{'新增违规' if zh else 'Regressions'}: {summary['regressions']}",
        f"{'已解决' if zh else 'Resolved'}: {summary['resolved']}",
        f"{'判定变化' if zh else 'Changed'}: {summary['changed']}",
        f"{'新增检查' if zh else 'Added'}: {summary['added']}",
        f"{'不再适用' if zh else 'Dropped'}: {summary['dropped']}",
        f"{'未变化' if zh else 'Unchanged'}: {summary['unchanged']}",
    ]
    summary_html = "".join(f"<div class=\"meta\">{_esc(part)}</div>" for part in summary_parts)
    disclaimer = _esc(DISCLAIMER["zh" if zh else "en"])
    scope_note = _esc(SCOPE_NOTE["zh" if zh else "en"])
    return f"""<!DOCTYPE html>
<html lang="{'zh' if zh else 'en'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ContractGuard Statute Comparison</title>
<style>{_CSS}</style>
</head>
<body>
<div class="page">
  <div class="header">
    <h1>ContractGuard Statute Comparison</h1>
    <div class="meta">{'之前' if zh else 'Before'}: {_esc(comparison.before_file)}</div>
    <div class="meta">{'之后' if zh else 'After'}: {_esc(comparison.after_file)}</div>
    <div class="meta">Contract type: {_esc(comparison.contract_type.replace("_", " ").title())}</div>
    <div class="meta">Jurisdiction: {_esc(comparison.jurisdiction)}</div>
    {summary_html}
  </div>
  {''.join(body_sections)}
  <div class="footer">
    <p>{disclaimer}</p>
    <p>{scope_note}</p>
    <p>Generated by ContractGuard.</p>
  </div>
</div>
</body>
</html>
"""


def write_pdf_report(result: AnalysisResult, lang: str = "en", path: str | None = None) -> str | None:
    """PDF next to the HTML report.

    Prefers weasyprint (full HTML fidelity) when the pdf extra is installed;
    otherwise falls back to the pure-python reportlab renderer so the export
    works on hosts without cairo/pango. Returns None only when neither
    backend is available.
    """
    try:
        from weasyprint import HTML
    except ImportError:
        HTML = None
    if path is None:
        import os
        import tempfile

        fd, path = tempfile.mkstemp(prefix="contractguard-", suffix=".pdf")
        os.close(fd)
    if HTML is not None:
        HTML(string=generate_html_report(result, lang)).write_pdf(path)
        return path
    try:
        from contractguard.pdf import render_pdf_report
    except ImportError:
        return None
    return render_pdf_report(result, lang, path)


def write_checklist_pdf(report: ChecklistReport, lang: str = "en", path: str | None = None) -> str | None:
    """PDF variant of a single-file statute-check report."""
    try:
        from weasyprint import HTML
    except ImportError:
        HTML = None
    if path is None:
        import os
        import tempfile

        fd, path = tempfile.mkstemp(prefix="contractguard-check-", suffix=".pdf")
        os.close(fd)
    if HTML is not None:
        HTML(string=generate_checklist_html(report, lang)).write_pdf(path)
        return path
    try:
        from contractguard.pdf import render_checklist_pdf
    except ImportError:
        return None
    return render_checklist_pdf(report, lang, path)


def write_directory_checklist_pdf(
    report: DirectoryCheckReport, lang: str = "en", path: str | None = None
) -> str | None:
    """PDF variant of a combined directory statute-check report."""
    try:
        from weasyprint import HTML
    except ImportError:
        HTML = None
    if path is None:
        import os
        import tempfile

        fd, path = tempfile.mkstemp(prefix="contractguard-dir-check-", suffix=".pdf")
        os.close(fd)
    if HTML is not None:
        HTML(string=generate_directory_checklist_html(report, lang)).write_pdf(path)
        return path
    try:
        from contractguard.pdf import render_directory_checklist_pdf
    except ImportError:
        return None
    return render_directory_checklist_pdf(report, lang, path)


def write_comparison_pdf(
    comparison: ContractComparison, lang: str = "en", path: str | None = None
) -> str | None:
    """PDF variant of the comparison report with the same fallback contract."""
    try:
        from weasyprint import HTML
    except ImportError:
        HTML = None
    if path is None:
        import os
        import tempfile

        fd, path = tempfile.mkstemp(prefix="contractguard-compare-", suffix=".pdf")
        os.close(fd)
    if HTML is not None:
        HTML(string=generate_comparison_html(comparison, lang)).write_pdf(path)
        return path
    try:
        from contractguard.pdf import render_comparison_pdf
    except ImportError:
        return None
    return render_comparison_pdf(comparison, lang, path)


def write_statute_comparison_pdf(
    comparison: StatuteComparison, lang: str = "en", path: str | None = None
) -> str | None:
    """PDF variant of the deterministic statute-check comparison."""
    try:
        from weasyprint import HTML
    except ImportError:
        HTML = None
    if path is None:
        import os
        import tempfile

        fd, path = tempfile.mkstemp(prefix="contractguard-statute-compare-", suffix=".pdf")
        os.close(fd)
    if HTML is not None:
        HTML(string=generate_statute_comparison_html(comparison, lang)).write_pdf(path)
        return path
    try:
        from contractguard.pdf import render_statute_comparison_pdf
    except ImportError:
        return None
    return render_statute_comparison_pdf(comparison, lang, path)
