"""Beautiful terminal report rendering using Rich."""

from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from contractguard.batch import BatchItem, summarize_batch
from contractguard.compare import ContractComparison
from contractguard.directory_check import DirectoryCheckReport
from contractguard.disclaimers import DISCLAIMER, SCOPE_NOTE
from contractguard.models import (
    AnalysisResult,
    ChecklistReport,
    Issue,
    Protection,
    Severity,
    StatuteCheck,
)
from contractguard.references import reference_for
from contractguard.statute_compare import StatuteComparison

console = Console()

GRADE_COLORS = {
    "A+": "bold green",
    "A": "green",
    "B+": "dark_green",
    "B": "yellow",
    "C+": "yellow",
    "C": "dark_orange",
    "D": "red",
    "F": "bold red",
}

SEVERITY_ICONS = {
    Severity.RED: "[bold red]\u2b24 RED FLAG[/bold red]",
    Severity.YELLOW: "[bold yellow]\u26a0 WARNING[/bold yellow]",
    Severity.GREEN: "[bold green]\u2714 GOOD[/bold green]",
}


def print_report(result: AnalysisResult, lang: str = "en") -> None:
    """Print a beautiful contract analysis report to the terminal."""
    console.print()

    # Header
    _print_header(result)
    console.print()

    # Summary
    _print_summary(result)
    console.print()

    # Red flags
    if result.red_flags:
        _print_issues(result.red_flags, "RED FLAGS", "red", "\u2b24", lang)
        console.print()

    # Warnings
    if result.warnings:
        _print_issues(result.warnings, "WARNINGS", "yellow", "\u26a0", lang)
        console.print()

    # Deterministic statute checks
    if result.statute_checks:
        print_statute_checks(result.statute_checks)
        console.print()

    # Good clauses
    if result.good_clauses:
        _print_protections(result.good_clauses)
        console.print()

    # Missing protections
    if result.missing_protections:
        _print_missing(result.missing_protections)
        console.print()

    # Score
    _print_score(result)
    console.print()


def _print_header(result: AnalysisResult) -> None:
    """Print the report header."""
    contract_label = result.contract_type.value.replace("_", " ").upper()
    header = Text()
    header.append("\u250c\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2510\n")
    header.append("\u2502  ", style="default")
    header.append("CONTRACTGUARD", style="bold cyan")
    header.append(" Analysis Report  \u2502\n")
    header.append(f"\u2502  Contract Type: {contract_label:<23}\u2502\n")
    header.append("\u2514\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2518")
    console.print(header)


def _print_summary(result: AnalysisResult) -> None:
    """Print the contract summary."""
    console.print(Panel(
        result.summary,
        title="[bold]Summary[/bold]",
        border_style="blue",
    ))

    if result.parties:
        console.print(f"  [bold]Parties:[/bold] {', '.join(result.parties)}")

    if result.key_terms:
        console.print("  [bold]Key Terms:[/bold]")
        for term in result.key_terms:
            console.print(f"    \u2022 {term}")


def _redline_label(lang: str) -> str:
    return "建议改写：" if lang == "zh" else "Suggested rewrite:"


def _print_issues(issues: list[Issue], title: str, color: str, icon: str, lang: str = "en") -> None:
    """Print red flags or warnings."""
    console.print(f"\n[bold {color}]{icon} {title} ({len(issues)} found)[/bold {color}]")
    console.print(f"[{color}]{'=' * 50}[/{color}]")

    for i, issue in enumerate(issues, 1):
        console.print(f"\n  [bold {color}]{i}. {issue.title}[/bold {color}]")
        console.print(f"     [dim]Clause: {issue.clause}[/dim]")
        console.print(f'     [italic]"{issue.quote}"[/italic]')
        console.print(f"     {issue.explanation}")
        console.print(f"     [bold]Suggestion:[/bold] {issue.suggestion}")
        if issue.redline:
            console.print(f"     [bold]{_redline_label(lang)}[/bold] {issue.redline}")


def _print_protections(protections: list[Protection]) -> None:
    """Print good clauses found."""
    console.print(f"\n[bold green]\u2714 PROTECTIONS ({len(protections)} found)[/bold green]")
    console.print(f"[green]{'=' * 50}[/green]")

    for p in protections:
        console.print(f"  [green]\u2714[/green] [bold]{p.title}[/bold] ({p.clause})")
        console.print(f"    {p.explanation}")


def _print_missing(missing: list[str]) -> None:
    """Print missing protections."""
    console.print(
        f"\n[bold dark_orange]\u2753 MISSING PROTECTIONS ({len(missing)})[/bold dark_orange]"
    )
    for item in missing:
        console.print(f"  [dark_orange]\u2717[/dark_orange] {item}")


def print_statute_checks(checks: list[StatuteCheck]) -> None:
    """Print deterministic statute-rule verdicts."""
    violations = sum(1 for c in checks if c.status.value == "violation")
    console.print(
        f"\n[bold cyan]§ STATUTE CHECKS ({violations} violation(s) of {len(checks)})[/bold cyan]"
    )
    console.print(f"[cyan]{'=' * 50}[/cyan]")
    style = {"violation": ("red", "x"), "ok": ("green", "v"), "unknown": ("dim", "?")}
    for check in checks:
        color, icon = style[check.status.value]
        console.print(f"  [{color}]{icon}[/{color}] [bold]{check.title}[/bold]")
        console.print(f"     [dim]{check.basis}[/dim]")
        ref = reference_for(check.rule_id)
        if ref:
            console.print(f"     [dim underline]{ref}[/dim underline]")
        console.print(f"     {check.detail}")
        if check.quote and check.status.value == "violation":
            console.print(f'     [italic]"{check.quote}"[/italic]')


def print_checklist_report(report: ChecklistReport, lang: str = "en") -> None:
    """Print an offline statute-check report without a fairness score."""
    console.print()
    console.print(f"[bold cyan]ContractGuard Statute Checks[/bold cyan] · {report.file}")
    console.print(f"[dim]{report.contract_type} · {report.jurisdiction}[/dim]")
    if report.statute_checks:
        print_statute_checks(report.statute_checks)
    else:
        console.print("\n[dim]No applicable statute rules ran.[/dim]")
    console.print(f"\n[dim]{DISCLAIMER['zh' if lang == 'zh' else 'en']}[/dim]")


def print_checklist_directory_report(report: DirectoryCheckReport, lang: str = "en") -> None:
    """Print a directory-wide checklist summary with detailed violations."""
    zh = lang == "zh"
    summary = report.summary()
    files_label = f"{summary['files']} 个文件" if zh else f"{summary['files']} file(s)"
    console.print()
    console.print(
        f"[bold cyan]ContractGuard Statute Checks[/bold cyan] · {escape(report.root)} "
        f"({files_label})"
    )
    console.print(f"[dim]{escape(report.contract_type)} · {escape(report.jurisdiction)}[/dim]")
    if not report.results and not report.errors:
        console.print(
            "\n[dim]未找到受支持的合同文件。[/dim]" if zh else "\n[dim]No supported contract files found.[/dim]"
        )
    for item in report.results:
        checks = item.statute_checks
        violations = sum(1 for check in checks if check.status.value == "violation")
        ok = sum(1 for check in checks if check.status.value == "ok")
        unknown = sum(1 for check in checks if check.status.value == "unknown")
        color = "red" if violations else "green"
        if zh:
            counts = f"{violations} 个违规 · {ok} 合规 · {unknown} 待定"
        else:
            counts = f"{violations} violation(s) · {ok} ok · {unknown} unknown"
        console.print(f"\n[bold]{escape(item.file)}[/bold] · [{color}]{counts}[/{color}]")
        if not checks:
            console.print(
                "  [dim]未运行适用的法条规则。[/dim]" if zh else "  [dim]No applicable statute rules ran.[/dim]"
            )
            continue
        for check in checks:
            if check.status.value != "violation":
                continue
            ref = reference_for(check.rule_id)
            if ref:
                basis = f"[link={escape(ref)}]{escape(check.basis)}[/link]"
            else:
                basis = escape(check.basis)
            console.print(f"  [red]x[/red] [bold]{escape(check.title)}[/bold] ({basis})")
            console.print(f"     {escape(check.detail)}")
            if check.quote:
                console.print(f'     [italic]"{escape(check.quote)}"[/italic]')
    for error in report.errors:
        console.print(
            f"\n[red]x[/red] [bold]{escape(error['file'])}[/bold]: {escape(error['error'])}"
        )
    if zh:
        console.print(
            f"\n[bold]汇总：[/bold]{summary['files']} 个文件，"
            f"{summary['violations']} 个违规，{summary['ok']} 合规，"
            f"{summary['unknown']} 待定，{summary['errors']} 个错误"
        )
    else:
        console.print(
            f"\n[bold]Summary:[/bold] {summary['files']} file(s), "
            f"{summary['violations']} violation(s), {summary['ok']} ok, "
            f"{summary['unknown']} unknown, {summary['errors']} error(s)"
        )
    console.print(f"\n[dim]{DISCLAIMER['zh' if zh else 'en']}[/dim]")


def _statute_markdown_lines(checks: list[StatuteCheck], lang: str = "en") -> list[str]:
    lines = ["", "## Statute Checks", ""]
    if not checks:
        lines.append("未运行适用的法条规则。" if lang == "zh" else "No applicable statute rules ran.")
        return lines
    for check in checks:
        icon = {"violation": "x", "ok": "v", "unknown": "?"}[check.status.value]
        ref = reference_for(check.rule_id)
        basis = f"[{check.basis}]({ref})" if ref else check.basis
        lines.append(f"- [{icon}] **{check.title}** ({basis})")
        lines.append(f"  {check.detail}")
        if check.quote and check.status.value == "violation":
            lines.append(f"  > {check.quote}")
    return lines


def generate_checklist_markdown(report: ChecklistReport, lang: str = "en") -> str:
    """Generate a markdown checklist-only report with disclaimer and scope."""
    zh = lang == "zh"
    lines = [
        "# ContractGuard 法条核查报告" if zh else "# ContractGuard Statute Check Report",
        "",
        f"**{'文件：' if zh else 'File:'}** {report.file}",
        f"**{'合同类型：' if zh else 'Contract Type:'}** {report.contract_type.replace('_', ' ').title()}",
        f"**{'法域：' if zh else 'Jurisdiction:'}** {report.jurisdiction}",
    ]
    lines.extend(_statute_markdown_lines(report.statute_checks, lang))
    lang_key = "zh" if zh else "en"
    lines.extend(["", "---", "", DISCLAIMER[lang_key], "", SCOPE_NOTE[lang_key]])
    return "\n".join(lines)


def generate_directory_checklist_markdown(
    report: DirectoryCheckReport, lang: str = "en"
) -> str:
    """Generate one combined markdown report for a directory check."""
    zh = lang == "zh"
    summary = report.summary()
    lines = [
        "# ContractGuard 目录法条核查报告" if zh else "# ContractGuard Directory Statute Check Report",
        "",
        f"**{'目录：' if zh else 'Directory:'}** {report.root}",
        f"**{'合同类型：' if zh else 'Contract Type:'}** {report.contract_type.replace('_', ' ').title()}",
        f"**{'法域：' if zh else 'Jurisdiction:'}** {report.jurisdiction}",
        "",
        "## 汇总" if zh else "## Summary",
        "",
    ]
    if zh:
        lines.append(
            f"- 文件：{summary['files']}（已处理 {summary['processed']}，错误 {summary['errors']}）"
        )
        lines.append(
            f"- 检查：{summary['checks']}（违规 {summary['violations']}，合规 {summary['ok']}，"
            f"待定 {summary['unknown']}）"
        )
        lines.append(f"- 存在违规的文件：{summary['files_with_violations']}")
    else:
        lines.append(
            f"- Files: {summary['files']} ({summary['processed']} processed, "
            f"{summary['errors']} error(s))"
        )
        lines.append(
            f"- Checks: {summary['checks']} ({summary['violations']} violation(s), "
            f"{summary['ok']} ok, {summary['unknown']} unknown)"
        )
        lines.append(f"- Files with violations: {summary['files_with_violations']}")
    for item in report.results:
        lines.extend(["", f"## {item.file}"])
        lines.extend(_statute_markdown_lines(item.statute_checks, lang)[3:])
    if report.errors:
        lines.extend(["", "## 错误" if zh else "## Errors", ""])
        for error in report.errors:
            lines.append(f"- `{error['file']}`: {error['error']}")
    lang_key = "zh" if zh else "en"
    lines.extend(["", "---", "", DISCLAIMER[lang_key], "", SCOPE_NOTE[lang_key]])
    return "\n".join(lines)


def _print_score(result: AnalysisResult) -> None:
    """Print the fairness score."""
    grade_color = GRADE_COLORS.get(result.fairness_grade, "white")
    score = result.fairness_score

    # Build score bar
    filled = score // 2
    empty = 50 - filled
    if score >= 70:
        bar_color = "green"
    elif score >= 50:
        bar_color = "yellow"
    else:
        bar_color = "red"

    # Py 3.10/3.11 don't allow backslash escapes inside f-string expressions; build pieces first.
    filled_bar = "\u2588" * filled
    empty_bar = "\u2591" * empty
    bar = f"[{bar_color}]{filled_bar}[/{bar_color}][dim]{empty_bar}[/dim]"

    console.print(Panel(
        f"  {bar}  [{grade_color}]{result.fairness_grade}[/{grade_color}]  ({score}/100)\n\n"
        f"  [bold red]{len(result.red_flags)}[/bold red] red flags  "
        f"[bold yellow]{len(result.warnings)}[/bold yellow] warnings  "
        f"[bold green]{len(result.good_clauses)}[/bold green] protections  "
        f"[bold dark_orange]{len(result.missing_protections)}[/bold dark_orange] missing",
        title="[bold]FAIRNESS SCORE[/bold]",
        border_style="cyan",
    ))


def generate_markdown_report(result: AnalysisResult, lang: str = "en") -> str:
    """Generate a markdown report string."""
    lines = [
        "# ContractGuard Analysis Report",
        "",
        f"**Contract Type:** {result.contract_type.value.replace('_', ' ').title()}",
        f"**Fairness Score:** {result.fairness_grade} ({result.fairness_score}/100)",
        f"**Parties:** {', '.join(result.parties)}",
        "",
        "## Summary",
        "",
        result.summary,
        "",
        "## Key Terms",
        "",
    ]
    for term in result.key_terms:
        lines.append(f"- {term}")

    if result.red_flags:
        lines.extend(["", "## Red Flags", ""])
        for i, issue in enumerate(result.red_flags, 1):
            lines.extend([
                f"### {i}. {issue.title}",
                "",
                f"**Clause:** {issue.clause}",
                "",
                f"> {issue.quote}",
                "",
                f"{issue.explanation}",
                "",
                f"**Suggestion:** {issue.suggestion}",
                "",
            ])
            if issue.redline:
                lines.extend([f"**{_redline_label(lang)}** {issue.redline}", ""])

    if result.warnings:
        lines.extend(["", "## Warnings", ""])
        for i, issue in enumerate(result.warnings, 1):
            lines.extend([
                f"### {i}. {issue.title}",
                "",
                f"**Clause:** {issue.clause}",
                "",
                f"> {issue.quote}",
                "",
                f"{issue.explanation}",
                "",
                f"**Suggestion:** {issue.suggestion}",
                "",
            ])
            if issue.redline:
                lines.extend([f"**{_redline_label(lang)}** {issue.redline}", ""])

    if result.statute_checks:
        lines.extend(_statute_markdown_lines(result.statute_checks, lang))

    if result.good_clauses:
        lines.extend(["", "## Protections Found", ""])
        for p in result.good_clauses:
            lines.append(f"- **{p.title}** ({p.clause}): {p.explanation}")

    if result.missing_protections:
        lines.extend(["", "## Missing Protections", ""])
        for item in result.missing_protections:
            lines.append(f"- {item}")

    lang_key = "zh" if lang == "zh" else "en"
    lines.extend(["", "---", "", DISCLAIMER[lang_key], "", SCOPE_NOTE[lang_key]])

    return "\n".join(lines)


def generate_comparison_markdown(comparison: ContractComparison, lang: str = "en") -> str:
    """Generate a markdown report for the diff between two contract versions."""
    zh = lang == "zh"
    delta = comparison.score_delta
    lines = [
        "# ContractGuard 合同对比报告" if zh else "# ContractGuard Contract Comparison",
        "",
        (
            f"**公平性评分：** {comparison.grade_before} ({comparison.score_before}/100)"
            f" → {comparison.grade_after} ({comparison.score_after}/100) ({delta:+d})"
            if zh
            else f"**Fairness:** {comparison.grade_before} ({comparison.score_before}/100)"
            f" → {comparison.grade_after} ({comparison.score_after}/100) ({delta:+d})"
        ),
        "",
    ]

    sections = [
        (
            "已解决的严重问题" if zh else "Red Flags Resolved",
            comparison.resolved_red_flags,
        ),
        (
            "新增严重问题" if zh else "New Red Flags",
            comparison.added_red_flags,
        ),
        (
            "已解决的提醒" if zh else "Warnings Resolved",
            comparison.resolved_warnings,
        ),
        (
            "新增提醒" if zh else "New Warnings",
            comparison.added_warnings,
        ),
    ]
    for heading, issues in sections:
        if not issues:
            continue
        lines.extend([f"## {heading}", ""])
        for i, issue in enumerate(issues, 1):
            lines.extend([
                f"### {i}. {issue.title}",
                "",
                f"**{'条款：' if zh else 'Clause:'}** {issue.clause}",
                "",
                f"> {issue.quote}",
                "",
                issue.explanation,
                "",
                f"**{'建议：' if zh else 'Suggestion:'}** {issue.suggestion}",
                "",
            ])
            if issue.redline:
                lines.extend([f"**{_redline_label(lang)}** {issue.redline}", ""])

    if not any(issues for _, issues in sections):
        lines.extend([
            "两个版本之间没有新增或解决的标记问题。" if zh
            else "No change in flagged issues between the two versions.",
            "",
        ])

    lang_key = "zh" if zh else "en"
    lines.extend(["---", "", DISCLAIMER[lang_key], "", SCOPE_NOTE[lang_key]])
    return "\n".join(lines)


def generate_statute_comparison_markdown(comparison: StatuteComparison, lang: str = "en") -> str:
    """Generate a markdown report for a deterministic statute-check diff."""
    zh = lang == "zh"
    summary = comparison.summary()
    labels = (
        {
            "summary": "汇总",
            "rules": "规则数",
            "regressions": "新增违规",
            "resolved": "已解决",
            "changed": "判定变化",
            "added": "新增检查",
            "dropped": "不再适用",
            "unchanged": "未变化",
        }
        if zh
        else {
            "summary": "Summary",
            "rules": "Rules",
            "regressions": "Regressions",
            "resolved": "Resolved",
            "changed": "Changed",
            "added": "Added",
            "dropped": "Dropped",
            "unchanged": "Unchanged",
        }
    )
    lines = [
        "# ContractGuard 法条对比报告" if zh else "# ContractGuard Statute Comparison",
        "",
        f"**{'之前：' if zh else 'Before:'}** {comparison.before_file}",
        f"**{'之后：' if zh else 'After:'}** {comparison.after_file}",
        f"**{'合同类型：' if zh else 'Contract type:'}** "
        f"{comparison.contract_type.replace('_', ' ').title()}",
        f"**{'法域：' if zh else 'Jurisdiction:'}** {comparison.jurisdiction}",
        "",
        f"## {labels['summary']}",
        "",
    ]
    for key in ("rules", "regressions", "resolved", "changed", "added", "dropped", "unchanged"):
        lines.append(f"- {labels[key]}: {summary[key]}")
    lines.append("")

    sections = [
        ("regression", "Regressions" if not zh else "新增违规"),
        ("resolved", "Resolved" if not zh else "已解决"),
        ("changed", "Changed" if not zh else "判定变化"),
        ("added", "Added checks" if not zh else "新增检查"),
        ("dropped", "Dropped checks" if not zh else "不再适用"),
    ]
    for kind, heading in sections:
        changes = [change for change in comparison.changes if change.kind == kind]
        if not changes:
            continue
        lines.extend([f"## {heading}", ""])
        for change in changes:
            check = change.after or change.before
            before_status = change.before.status.value if change.before else "none"
            after_status = change.after.status.value if change.after else "none"
            ref = reference_for(change.rule_id)
            basis = f"[{check.basis}]({ref})" if ref else check.basis
            lines.append(
                f"- **{check.title}** (`{change.rule_id}`): {before_status} → {after_status}"
            )
            lines.append(f"  - {'依据' if zh else 'Basis'}: {basis}")
            if change.before:
                lines.append(
                    f"  - {'之前' if zh else 'Before'}: {change.before.detail}"
                )
                if change.before.quote:
                    lines.append(f"    > {change.before.quote}")
            if change.after:
                lines.append(
                    f"  - {'之后' if zh else 'After'}: {change.after.detail}"
                )
                if change.after.quote:
                    lines.append(f"    > {change.after.quote}")
        lines.append("")

    if not comparison.changes:
        lines.extend(
            [
                "两个版本之间的法条核查结论没有变化。"
                if zh
                else "No statute-check status changed between the two versions.",
                "",
            ]
        )

    lang_key = "zh" if zh else "en"
    lines.extend(["---", "", DISCLAIMER[lang_key], "", SCOPE_NOTE[lang_key]])
    return "\n".join(lines)


def print_batch_summary(items: list[BatchItem]) -> None:
    """Print a table summarizing a batch run: one row per contract, plus totals."""
    summary = summarize_batch(items)

    table = Table(title="Batch Scan Results", title_style="bold", header_style="bold")
    table.add_column("Contract")
    table.add_column("Type")
    table.add_column("Grade", justify="center")
    table.add_column("Score", justify="right")
    table.add_column("Red", justify="right")
    table.add_column("Warn", justify="right")

    for item in items:
        name = Path(item.path).name
        if item.result is None:
            table.add_row(name, "[red]error[/red]", "-", "-", "-", "-")
            continue
        result = item.result
        grade_color = GRADE_COLORS.get(result.fairness_grade, "white")
        table.add_row(
            name,
            result.contract_type.value.replace("_", " ").title(),
            f"[{grade_color}]{result.fairness_grade}[/{grade_color}]",
            f"{result.fairness_score}/100",
            str(len(result.red_flags)),
            str(len(result.warnings)),
        )

    console.print()
    console.print(table)
    console.print(
        f"\n[bold]{summary.succeeded}[/bold] analyzed"
        + (f", [red]{summary.failed} failed[/red]" if summary.failed else "")
        + f" · [bold red]{summary.total_red_flags}[/bold red] red flags"
        + f" · [bold yellow]{summary.total_warnings}[/bold yellow] warnings"
    )


def print_comparison(comparison: ContractComparison) -> None:
    """Print what changed between two analyzed versions of a contract."""
    delta = comparison.score_delta
    if delta > 0:
        arrow, color = "↑", "green"
    elif delta < 0:
        arrow, color = "↓", "red"
    else:
        arrow, color = "→", "white"

    console.print()
    console.print(Panel(
        f"Fairness: [bold]{comparison.grade_before}[/bold] ({comparison.score_before}/100)"
        f"  →  [bold]{comparison.grade_after}[/bold] ({comparison.score_after}/100)"
        f"   [{color}]{arrow} {delta:+d}[/{color}]",
        title="Contract Comparison",
        border_style=color,
    ))

    def _list(issues: list[Issue], title: str, color: str, icon: str) -> None:
        if not issues:
            return
        console.print(f"\n[bold {color}]{icon} {title}[/bold {color}]")
        for issue in issues:
            console.print(f"  [{color}]•[/{color}] {issue.title} ({issue.clause})")

    _list(comparison.resolved_red_flags, "Red flags resolved", "green", "✔")
    _list(comparison.added_red_flags, "New red flags", "red", "⬤")
    _list(comparison.resolved_warnings, "Warnings resolved", "green", "✔")
    _list(comparison.added_warnings, "New warnings", "yellow", "⚠")

    if not any([
        comparison.resolved_red_flags, comparison.added_red_flags,
        comparison.resolved_warnings, comparison.added_warnings,
    ]):
        console.print("\n[dim]No change in flagged issues between the two versions.[/dim]")


def print_statute_comparison(comparison: StatuteComparison, lang: str = "en") -> None:
    """Print a deterministic statute-check diff to the terminal."""
    zh = lang == "zh"
    summary = comparison.summary()
    if summary["regressions"]:
        border = "red"
    elif summary["resolved"]:
        border = "green"
    else:
        border = "cyan"
    console.print()
    if zh:
        panel_text = (
            f"规则：{summary['rules']}   新增违规：{summary['regressions']}   "
            f"已解决：{summary['resolved']}   判定变化：{summary['changed']}   "
            f"新增检查：{summary['added']}   不再适用：{summary['dropped']}\n"
            f"未变化：{summary['unchanged']}"
        )
        panel_title = "法条核查对比"
    else:
        panel_text = (
            f"Rules: {summary['rules']}   regressions: {summary['regressions']}   "
            f"resolved: {summary['resolved']}   changed: {summary['changed']}   "
            f"added: {summary['added']}   dropped: {summary['dropped']}\n"
            f"unchanged: {summary['unchanged']}"
        )
        panel_title = "Statute Check Comparison"
    console.print(Panel(panel_text, title=panel_title, border_style=border))
    console.print(
        f"[dim]{escape(comparison.before_file)} → {escape(comparison.after_file)} · "
        f"{escape(comparison.contract_type)} · {escape(comparison.jurisdiction)}[/dim]"
    )

    sections = [
        ("regression", "Regressions" if not zh else "新增违规", "red", "x"),
        ("resolved", "Resolved" if not zh else "已解决", "green", "v"),
        ("changed", "Changed" if not zh else "判定变化", "yellow", "~"),
        ("added", "Added checks" if not zh else "新增检查", "cyan", "+"),
        ("dropped", "Dropped checks" if not zh else "不再适用", "dim", "-"),
    ]
    for kind, heading, color, icon in sections:
        changes = [change for change in comparison.changes if change.kind == kind]
        if not changes:
            continue
        console.print(f"\n[bold {color}]{icon} {heading} ({len(changes)})[/bold {color}]")
        for change in changes:
            check = change.after or change.before
            before_status = change.before.status.value if change.before else "none"
            after_status = change.after.status.value if change.after else "none"
            console.print(
                f"  [{color}]•[/{color}] [bold]{escape(check.title)}[/bold] "
                f"({escape(change.rule_id)}): {before_status} → {after_status}"
            )
            for label, item in (("Before" if not zh else "之前", change.before),
                                ("After" if not zh else "之后", change.after)):
                if item is None:
                    continue
                console.print(f"     [dim]{label}:[/dim] {escape(item.detail)}")
                if item.quote:
                    console.print(f'     [italic]"{escape(item.quote)}"[/italic]')

    if not comparison.changes:
        console.print(
            "\n[dim]两个版本之间的法条核查结论没有变化。[/dim]"
            if zh
            else "\n[dim]No statute-check status changed between the two versions.[/dim]"
        )
    console.print(f"\n[dim]{DISCLAIMER['zh' if zh else 'en']}[/dim]")
