"""Command-line interface for contractguard."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from rich.console import Console

from contractguard import __version__

console = Console()


@click.group()
@click.version_option(__version__, prog_name="contractguard")
def main():
    """AI agent that reads the fine print so you don't have to.

    Upload any contract and get instant analysis of red flags,
    unfair terms, and missing protections.
    """
    pass


@main.command()
@click.argument("file", type=click.Path(exists=True))
@click.option("--model", "-m", default=None, help="LLM model to use (default: anthropic/claude-sonnet-4)")
@click.option("--api-key", "-k", envvar="OPENROUTER_API_KEY", help="API key (or set OPENROUTER_API_KEY)")
@click.option("--base-url", "-u", envvar="OPENROUTER_BASE_URL", help="API base URL")
@click.option("--output", "-o", type=click.Path(),
              help="Save report to file (.html writes self-contained HTML, .pdf a clean PDF)")
@click.option("--json", "json_output", is_flag=True, help="Output raw JSON instead of formatted report")
@click.option("--lang", "-l", type=click.Choice(["en", "zh"]), default="en", help="Analysis language (en or zh)")
@click.option("--jurisdiction", "-j", type=click.Choice(["auto", "cn", "us-ca"]), default="auto",
              help="Jurisdiction for the statute checks (default: auto-detect)")
@click.option("--no-checklist", is_flag=True, help="Skip the deterministic statute checks")
def scan(file: str, model: str | None, api_key: str | None, base_url: str | None,
         output: str | None, json_output: bool, lang: str, jurisdiction: str, no_checklist: bool):
    """Scan a contract for red flags and unfair terms.

    Supports PDF, DOCX, and TXT files.

    \b
    Examples:
        contractguard scan lease.pdf
        contractguard scan contract.docx --model openai/gpt-4o
        contractguard scan nda.txt -o report.md
        contractguard scan lease.pdf --jurisdiction us-ca
    """
    from contractguard.analyzer import DEFAULT_MODEL, analyze_contract
    from contractguard.parser import extract_text
    from contractguard.report import print_report

    # Progress chrome must not pollute stdout when the payload is JSON for a
    # pipe; status lines go to stderr instead. Non-JSON output keeps using the
    # module console (and must stay bound in that branch).
    output_console = Console(stderr=True) if json_output else console

    model = model or DEFAULT_MODEL

    # Step 1: Parse document
    with output_console.status("[bold blue]Parsing document...[/bold blue]"):
        try:
            text = extract_text(file)
        except Exception as e:
            output_console.print(f"[bold red]Error:[/bold red] {e}")
            sys.exit(1)

    output_console.print(f"[green]\u2714[/green] Parsed {Path(file).name} ({len(text):,} characters)")

    # Step 2: Analyze with LLM
    with output_console.status(f"[bold blue]Analyzing contract with {model}...[/bold blue]"):
        try:
            result = analyze_contract(
                contract_text=text,
                model=model,
                api_key=api_key,
                base_url=base_url,
                lang=lang,
            )
        except Exception as e:
            output_console.print(f"[bold red]Error:[/bold red] {e}")
            sys.exit(1)

    # Step 3: Deterministic statute checks (no LLM involved)
    if not no_checklist:
        from contractguard.checklist import run_checklist
        result.statute_checks = run_checklist(text, result.contract_type.value, lang, jurisdiction=jurisdiction)

    # Step 4: Output results
    if json_output:
        # Rich soft-wraps at console width even when piped, corrupting JSON
        # strings; stdout gets the payload untouched so `| jq` keeps working.
        print(result.to_json(indent=2))
    else:
        print_report(result, lang)

    # Step 4: Save report if requested
    if output:
        _write_report(result, output, json_output=json_output, lang=lang)
        output_console.print(f"\n[green]\u2714[/green] Report saved to {output}")


@main.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--model", "-m", default=None, help="LLM model to use (default: anthropic/claude-sonnet-4)")
@click.option("--api-key", "-k", envvar="OPENROUTER_API_KEY", help="API key (or set OPENROUTER_API_KEY)")
@click.option("--base-url", "-u", envvar="OPENROUTER_BASE_URL", help="API base URL")
@click.option("--lang", "-l", type=click.Choice(["en", "zh"]), default="en", help="Analysis language (en or zh)")
@click.option("--jurisdiction", "-j", type=click.Choice(["auto", "cn", "us-ca"]), default="auto",
              help="Jurisdiction for the statute checks (default: auto-detect)")
@click.option("--output-dir", "-o", type=click.Path(), help="Save a markdown report per contract into this directory.")
def batch(path: str, model: str | None, api_key: str | None, base_url: str | None,
          lang: str, jurisdiction: str, output_dir: str | None):
    """Scan multiple contracts at once: a folder (searched recursively) or a single file.

    \b
    Examples:
        contractguard batch ./contracts/
        contractguard batch ./contracts/ -o reports/
    """
    from contractguard.analyzer import DEFAULT_MODEL, analyze_contract
    from contractguard.batch import BatchItem, analyze_paths, discover_contracts
    from contractguard.checklist import run_checklist
    from contractguard.parser import extract_text
    from contractguard.report import generate_markdown_report, print_batch_summary

    model = model or DEFAULT_MODEL
    paths = discover_contracts(path)
    if not paths:
        console.print("[yellow]No supported contract files found.[/yellow]")
        return

    console.print(f"[bold blue]Scanning {len(paths)} contract(s)...[/bold blue]")

    def _analyze(p: Path) -> object:
        text = extract_text(p)
        result = analyze_contract(
            contract_text=text,
            model=model,
            api_key=api_key,
            base_url=base_url,
            lang=lang,
        )
        result.statute_checks = run_checklist(text, result.contract_type.value, lang, jurisdiction=jurisdiction)
        return result

    def _progress(item: BatchItem) -> None:
        name = Path(item.path).name
        if item.ok:
            console.print(f"[green]✔[/green] {name}")
        else:
            console.print(f"[red]✘[/red] {name}: {item.error}")

    items = analyze_paths(paths, _analyze, on_result=_progress)
    print_batch_summary(items)

    if output_dir:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        for item in items:
            if item.result is None:
                continue
            (out / (Path(item.path).stem + ".md")).write_text(
                generate_markdown_report(item.result, lang), encoding="utf-8"
            )
        console.print(f"\n[green]✔[/green] Reports saved to {output_dir}")


@main.command()
@click.argument("before", type=click.Path(exists=True))
@click.argument("after", type=click.Path(exists=True))
@click.option("--model", "-m", default=None, help="LLM model to use (default: anthropic/claude-sonnet-4)")
@click.option("--api-key", "-k", envvar="OPENROUTER_API_KEY", help="API key (or set OPENROUTER_API_KEY)")
@click.option("--base-url", "-u", envvar="OPENROUTER_BASE_URL", help="API base URL")
@click.option("--lang", "-l", type=click.Choice(["en", "zh"]), default="en", help="Analysis language (en or zh)")
@click.option("--output", "-o", type=click.Path(),
              help="Save comparison to .md, .html, .pdf, or .json")
@click.option("--json", "json_output", is_flag=True, help="Output raw JSON instead of formatted comparison")
@click.option("--statute-only", is_flag=True,
              help="Compare deterministic statute checks only, without an LLM or API key")
@click.option("--jurisdiction", "-j", type=click.Choice(["auto", "cn", "us-ca"]), default="auto",
              help="Jurisdiction for --statute-only checks (default: auto-detect)")
@click.option("--contract-type", "-t",
              type=click.Choice(["auto", "lease", "employment", "freelance", "saas_tos", "loan"]),
              default="auto", help="Contract type hint for --statute-only checks")
@click.option("--rule", "rules", multiple=True, metavar="RULE_ID",
              help="Only compare the named statute rule (repeatable, --statute-only)")
@click.option("--fail-on-regression", is_flag=True,
              help="Exit with status 1 when --statute-only turns a non-violation into a violation")
def compare(before: str, after: str, model: str | None, api_key: str | None,
            base_url: str | None, lang: str, output: str | None, json_output: bool,
            statute_only: bool, jurisdiction: str, contract_type: str,
            rules: tuple[str, ...], fail_on_regression: bool):
    """Compare two versions of a contract and show what changed.

    \b
    Examples:
        contractguard compare lease-v1.pdf lease-v2.pdf
        contractguard compare lease-v1.pdf lease-v2.pdf -o diff.html
        contractguard compare lease-v1.pdf lease-v2.pdf --json
        contractguard compare lease-v1.pdf lease-v2.pdf --statute-only --fail-on-regression
    """
    if statute_only:
        from click.core import ParameterSource

        from contractguard.checklist import known_rule_ids, run_checklist
        from contractguard.models import ChecklistReport
        from contractguard.parser import extract_text
        from contractguard.report import print_statute_comparison
        from contractguard.statute_compare import compare_checklists

        ctx = click.get_current_context()
        for name in ("model", "api_key", "base_url"):
            if ctx.get_parameter_source(name) == ParameterSource.COMMANDLINE:
                raise click.UsageError(
                    f"--{name.replace('_', '-')} cannot be used with --statute-only"
                )
        requested_rules = frozenset(rules) if rules else None
        if requested_rules:
            unknown = sorted(requested_rules - set(known_rule_ids()))
            if unknown:
                raise click.UsageError(
                    f"unknown rule ID(s): {', '.join(unknown)}; "
                    f"available: {', '.join(sorted(known_rule_ids()))}"
                )
        resolved_type = "unknown" if contract_type == "auto" else contract_type
        output_console = Console(stderr=True) if json_output else console

        def _checks(path: str, label: str):
            try:
                text = extract_text(path)
            except Exception as e:  # noqa: BLE001 - mirror check's clean input error
                output_console.print(f"[bold red]Error reading {label}:[/bold red] {e}")
                sys.exit(1)
            return run_checklist(
                text,
                resolved_type,
                lang,
                jurisdiction=jurisdiction,
                only_rules=requested_rules,
            )

        before_checks = _checks(before, Path(before).name)
        after_checks = _checks(after, Path(after).name)
        if requested_rules and not before_checks and not after_checks:
            raise click.UsageError(
                "requested rule(s) matched no checks for either contract; "
                "check --jurisdiction and --contract-type"
            )
        comparison = compare_checklists(
            ChecklistReport(
                file=Path(before).name,
                contract_type=resolved_type,
                jurisdiction=jurisdiction,
                statute_checks=before_checks,
            ),
            ChecklistReport(
                file=Path(after).name,
                contract_type=resolved_type,
                jurisdiction=jurisdiction,
                statute_checks=after_checks,
            ),
        )
        if json_output:
            print(comparison.to_json(indent=2))
        else:
            print_statute_comparison(comparison, lang)
        if output:
            _write_statute_comparison(comparison, output, json_output=json_output, lang=lang)
            output_console.print(f"\n[green]✔[/green] Comparison saved to {output}")
        if fail_on_regression and comparison.has_regressions:
            sys.exit(1)
        return

    if (
        jurisdiction != "auto"
        or contract_type != "auto"
        or rules
        or fail_on_regression
    ):
        raise click.UsageError(
            "--jurisdiction, --contract-type, --rule, and --fail-on-regression "
            "require --statute-only"
        )

    from contractguard.analyzer import DEFAULT_MODEL, analyze_contract
    from contractguard.compare import compare_results
    from contractguard.parser import extract_text
    from contractguard.report import print_comparison

    output_console = Console(stderr=True) if json_output else console
    model = model or DEFAULT_MODEL

    def _analyze(path: str, label: str) -> object:
        with output_console.status(f"[bold blue]Analyzing {label}...[/bold blue]"):
            try:
                return analyze_contract(
                    contract_text=extract_text(path),
                    model=model,
                    api_key=api_key,
                    base_url=base_url,
                    lang=lang,
                )
            except Exception as e:
                output_console.print(f"[bold red]Error analyzing {label}:[/bold red] {e}")
                sys.exit(1)

    before_result = _analyze(before, Path(before).name)
    after_result = _analyze(after, Path(after).name)
    comparison = compare_results(before_result, after_result)
    if json_output:
        print(comparison.to_json(indent=2))
    else:
        print_comparison(comparison)
    if output:
        _write_comparison(comparison, output, json_output=json_output, lang=lang)
        output_console.print(f"\n[green]✔[/green] Comparison saved to {output}")


@main.command()
@click.argument("path", metavar="PATH", type=click.Path(exists=True, path_type=Path))
@click.option("--jurisdiction", "-j", type=click.Choice(["auto", "cn", "us-ca"]), default="auto",
              help="Jurisdiction for the statute checks (default: auto-detect)")
@click.option("--contract-type", "-t",
              type=click.Choice(["auto", "lease", "employment", "freelance", "saas_tos", "loan"]),
              default="auto", help="Contract type hint (default: topic-based auto-selection)")
@click.option("--lang", "-l", type=click.Choice(["en", "zh"]), default="en", help="Report language (en or zh)")
@click.option("--json", "json_output", is_flag=True, help="Output raw JSON instead of a formatted report")
@click.option("--output", "-o", type=click.Path(),
              help="Save report to .md, .html, .json, or .pdf (single file; combined report for a directory)")
@click.option("--output-dir", type=click.Path(file_okay=False, path_type=Path),
              help="Save one Markdown report per file (directory input)")
@click.option("--rule", "rules", multiple=True, metavar="RULE_ID",
              help="Only run the named statute rule (repeatable)")
@click.option("--fail-on-violation", is_flag=True,
              help="Exit with status 1 when any statute check reports a violation")
def check(path: Path, jurisdiction: str, contract_type: str, lang: str,
          json_output: bool, output: str | None, output_dir: Path | None,
          rules: tuple[str, ...], fail_on_violation: bool):
    """Run deterministic statute checks without an LLM or API key.

    Accepts one file or a directory (searched recursively for PDF, DOCX, RTF,
    TXT, and Markdown files). In a directory, one unreadable file is reported
    without aborting the rest.

    \b
    Examples:
        contractguard check lease.pdf
        contractguard check lease.pdf --jurisdiction us-ca --json
        contractguard check lease.pdf --output report.pdf
        contractguard check labor.docx --contract-type employment --fail-on-violation
        contractguard check ./contracts --json --fail-on-violation
        contractguard check ./contracts --output report.html
        contractguard check ./contracts --output-dir reports/
        contractguard check lease.pdf --rule us_ca_security_deposit_cap --fail-on-violation
    """
    from contractguard.checklist import known_rule_ids, run_checklist
    from contractguard.directory_check import check_directory
    from contractguard.models import ChecklistReport
    from contractguard.parser import extract_text
    from contractguard.report import print_checklist_directory_report, print_checklist_report

    output_console = Console(stderr=True) if json_output else console
    resolved_type = "unknown" if contract_type == "auto" else contract_type
    requested_rules = frozenset(rules) if rules else None
    if requested_rules:
        unknown = sorted(requested_rules - set(known_rule_ids()))
        if unknown:
            raise click.UsageError(
                f"unknown rule ID(s): {', '.join(unknown)}; "
                f"available: {', '.join(sorted(known_rule_ids()))}"
            )

    if path.is_dir():
        if output and output_dir:
            raise click.UsageError("use either --output or --output-dir, not both")
        root_resolved = path.resolve()
        if output:
            out_resolved = Path(output).resolve()
            if out_resolved == root_resolved or out_resolved.is_relative_to(root_resolved):
                raise click.UsageError("--output must be outside the input directory")
            if out_resolved.exists() and out_resolved.is_dir():
                raise click.UsageError("--output must be a file path")
        if output_dir:
            out_resolved = output_dir.resolve()
            if (
                out_resolved == root_resolved
                or out_resolved.is_relative_to(root_resolved)
                or root_resolved.is_relative_to(out_resolved)
            ):
                raise click.UsageError("--output-dir must be outside the input directory")
        report = check_directory(
            path, resolved_type, lang, jurisdiction=jurisdiction, only_rules=requested_rules
        )
        if requested_rules and report.summary()["checks"] == 0 and not report.errors:
            raise click.UsageError(
                "requested rule(s) matched no checks in this directory; "
                "check --jurisdiction and --contract-type"
            )
        if json_output:
            print(report.to_json(indent=2))
        else:
            print_checklist_directory_report(report, lang)
        if output:
            _write_directory_checklist(report, output, json_output=json_output, lang=lang)
            output_console.print(f"\n[green]✔[/green] Report saved to {output}")
        if output_dir:
            written = 0
            for item in report.results:
                target = output_dir / (item.file + ".md")
                target.parent.mkdir(parents=True, exist_ok=True)
                _write_checklist(item, str(target), lang=lang)
                written += 1
            if written:
                output_console.print(f"\n[green]✔[/green] {written} report(s) saved to {output_dir}")
        if report.errors or (fail_on_violation and report.summary()["violations"]):
            sys.exit(1)
        return
    if output_dir:
        raise click.UsageError("--output-dir applies to a directory; use --output for a single file")

    try:
        text = extract_text(path)
    except Exception as e:
        output_console.print(f"[bold red]Error:[/bold red] {e}")
        sys.exit(1)

    checks = run_checklist(
        text, resolved_type, lang, jurisdiction=jurisdiction, only_rules=requested_rules
    )
    if requested_rules and not checks:
        raise click.UsageError(
            "requested rule(s) matched no checks for this contract; "
            "check --jurisdiction and --contract-type"
        )
    report = ChecklistReport(
        file=path.name,
        contract_type=resolved_type,
        jurisdiction=jurisdiction,
        statute_checks=checks,
    )
    if json_output:
        print(report.to_json(indent=2))
    else:
        print_checklist_report(report, lang)
    if output:
        _write_checklist(report, output, json_output=json_output, lang=lang)
        output_console.print(f"\n[green]✔[/green] Report saved to {output}")
    if fail_on_violation and any(c.status.value == "violation" for c in checks):
        sys.exit(1)


@main.command()
@click.option("--path", "corpus_dir", type=click.Path(exists=True, file_okay=False, path_type=Path),
              default=None, help="Corpus directory (default: bundled corpus)")
@click.option("--json", "json_output", is_flag=True, help="Output raw JSON instead of formatted output")
def corpus(corpus_dir: Path | None, json_output: bool):
    """Run the regression corpus of full-length sample contracts offline.

    \b
    Examples:
        contractguard corpus
        contractguard corpus --json
        contractguard corpus --path ./corpus
    """
    from contractguard.corpus import CORPUS_DIR, run_corpus

    root = corpus_dir or CORPUS_DIR
    try:
        report = run_corpus(root)
    except (OSError, ValueError, KeyError) as e:
        if json_output:
            print(json.dumps({"ok": False, "error": str(e)}, indent=2))
        else:
            console.print(f"[bold red]Error:[/bold red] {e}")
        sys.exit(2)

    payload = {
        "ok": report.ok,
        "cases": report.cases,
        "checks": report.checks,
        "mismatches": [
            {
                "case": mismatch.case,
                "rule_id": mismatch.rule_id,
                "expected": mismatch.expected.name,
                "actual": mismatch.actual.name,
            }
            for mismatch in report.mismatches
        ],
    }
    if json_output:
        print(json.dumps(payload, indent=2))
    elif report.ok:
        console.print(
            f"[green]✔[/green] Corpus OK: {report.cases} cases, "
            f"{report.checks} checks, 0 mismatches"
        )
    else:
        console.print(f"[bold red]Corpus mismatches ({len(report.mismatches)}):[/bold red]")
        for mismatch in report.mismatches:
            console.print(
                f"  {mismatch.case}: {mismatch.rule_id} expected "
                f"{mismatch.expected.name}, got {mismatch.actual.name}"
            )
    if not report.ok:
        sys.exit(1)


@main.command()
def web():
    """Launch the web UI (requires: pip install contractguard[web])."""
    try:
        from contractguard.web import main as launch
    except ImportError:
        console.print("[red]Gradio not installed.[/red] Run: pip install contractguard[web]")
        return
    launch()


def _write_report(result, output: str, json_output: bool = False, lang: str = "en") -> None:
    from contractguard.html import generate_html_report, write_pdf_report
    from contractguard.report import generate_markdown_report

    if json_output or output.lower().endswith(".json"):
        content = result.to_json(indent=2) + "\n"
    elif output.lower().endswith((".html", ".htm")):
        content = generate_html_report(result, lang)
    else:
        content = generate_markdown_report(result, lang)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not json_output and output.lower().endswith(".pdf"):
        # PDF is binary: render through the pdf pipeline instead of writing text.
        if write_pdf_report(result, lang, str(output_path)) is None:
            raise click.ClickException(
                "PDF export needs reportlab (bundled by default) or the pdf extra."
            )
        return
    output_path.write_text(content, encoding="utf-8")


def _write_checklist(report, output: str, json_output: bool = False, lang: str = "en") -> None:
    from contractguard.html import generate_checklist_html, write_checklist_pdf
    from contractguard.report import generate_checklist_markdown

    lower = output.lower()
    is_json = json_output or lower.endswith(".json")
    if is_json:
        content = report.to_json(indent=2) + "\n"
    elif lower.endswith((".html", ".htm")):
        content = generate_checklist_html(report, lang)
    else:
        content = generate_checklist_markdown(report, lang)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if lower.endswith(".pdf") and not is_json:
        if write_checklist_pdf(report, lang, str(output_path)) is None:
            raise click.ClickException(
                "PDF export needs reportlab (bundled by default) or the pdf extra."
            )
        return
    output_path.write_text(content, encoding="utf-8")


def _write_directory_checklist(
    report, output: str, json_output: bool = False, lang: str = "en"
) -> None:
    from contractguard.html import generate_directory_checklist_html, write_directory_checklist_pdf
    from contractguard.report import generate_directory_checklist_markdown

    lower = output.lower()
    is_json = json_output or lower.endswith(".json")
    if is_json:
        content = report.to_json(indent=2) + "\n"
    elif lower.endswith((".html", ".htm")):
        content = generate_directory_checklist_html(report, lang)
    else:
        content = generate_directory_checklist_markdown(report, lang)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if lower.endswith(".pdf") and not is_json:
        if write_directory_checklist_pdf(report, lang, str(output_path)) is None:
            raise click.ClickException(
                "PDF export needs reportlab (bundled by default) or the pdf extra."
            )
        return
    output_path.write_text(content, encoding="utf-8")


def _write_comparison(comparison, output: str, json_output: bool = False, lang: str = "en") -> None:
    from contractguard.html import generate_comparison_html, write_comparison_pdf
    from contractguard.report import generate_comparison_markdown

    lower = output.lower()
    is_json = json_output or lower.endswith(".json")
    if is_json:
        content = comparison.to_json(indent=2) + "\n"
    elif lower.endswith((".html", ".htm")):
        content = generate_comparison_html(comparison, lang)
    else:
        content = generate_comparison_markdown(comparison, lang)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not is_json and lower.endswith(".pdf"):
        if write_comparison_pdf(comparison, lang, str(output_path)) is None:
            raise click.ClickException(
                "PDF export needs reportlab (bundled by default) or the pdf extra."
            )
        return
    output_path.write_text(content, encoding="utf-8")


def _write_statute_comparison(
    comparison, output: str, json_output: bool = False, lang: str = "en"
) -> None:
    from contractguard.html import generate_statute_comparison_html, write_statute_comparison_pdf
    from contractguard.report import generate_statute_comparison_markdown

    lower = output.lower()
    is_json = json_output or lower.endswith(".json")
    if is_json:
        content = comparison.to_json(indent=2) + "\n"
    elif lower.endswith((".html", ".htm")):
        content = generate_statute_comparison_html(comparison, lang)
    else:
        content = generate_statute_comparison_markdown(comparison, lang)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not is_json and lower.endswith(".pdf"):
        if write_statute_comparison_pdf(comparison, lang, str(output_path)) is None:
            raise click.ClickException(
                "PDF export needs reportlab (bundled by default) or the pdf extra."
            )
        return
    output_path.write_text(content, encoding="utf-8")
