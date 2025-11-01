"""Typer-based command line interface for pr_recommend."""
from __future__ import annotations

from typing import Any

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn
from rich.syntax import Syntax
from rich.table import Table

from pr_recommend.core import get_config, github_client, searcher, updater

DEFAULT_FETCH_LIMIT = get_config().fetch_limit

app = typer.Typer(help="Search historical pull requests by intent.")
console = Console()


@app.command()
def sync(
    repo: str = typer.Option(..., "--repo", "-r", help="Repository in owner/name format."),
    limit: int = typer.Option(
        DEFAULT_FETCH_LIMIT,
        help=f"Maximum number of pull requests to fetch (default: {DEFAULT_FETCH_LIMIT}).",
    ),
    force_sync: bool = typer.Option(
        False,
        '--force-sync',
        help='Ignore cached sync metadata and reindex from scratch.',
    ),
) -> None:
    """Synchronize the local index with GitHub."""
    progress_columns = [
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=None),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
    ]

    summary = None

    with Progress(*progress_columns, console=console) as progress:
        task_id: int | None = None

        def progress_callback(event: str, **payload):
            nonlocal task_id
            if event == "fetch_start":
                progress.console.log(
                    f"[bold cyan]Fetching pull requests[/] for {repo} from GitHub..."
                )
                return
            if event == "fetch_complete":
                fetched = int(payload.get("fetched", 0) or 0)
                progress.console.log(
                    f"Fetched {fetched} pull request{'s' if fetched != 1 else ''} from GitHub."
                )
                return
            if event == "start":
                if task_id is not None:
                    return
                total = int(payload.get("total", 0) or 0)
                if total <= 0:
                    return
                task_id = progress.add_task("Indexing pull requests", total=total)
                return
            if event == "index" and task_id is not None:
                pr = payload.get("pr") or {}
                number = pr.get("number") or "?"
                title = (pr.get("title") or "(no title)").strip()
                desc = f"Indexing PR #{number}: {title}"[:80]
                progress.update(task_id, advance=1, description=desc)

        summary = updater.sync_latest(
            repo,
            limit=limit,
            progress_callback=progress_callback,
            force=force_sync,
        )

    if summary is None:
        return

    console.print(
        f"Indexed {summary['indexed']} pull requests for [bold]{repo}[/bold]."
    )
    if summary.get("last_synced_at"):
        console.print(f"Last synced at: {summary['last_synced_at']}")


@app.command()
def search(
    intent: str = typer.Argument(..., help="Natural language description of what you are looking for."),
    repo: str = typer.Option(..., "--repo", "-r", help="Repository in owner/name format."),
    limit: int = typer.Option(5, help="Number of results to return."),
    full: bool = typer.Option(False, "--full", help="Display diff hunks for each result."),
) -> None:
    """Search for pull requests similar to an intent string."""
    llm_stats: dict[str, Any] = {}
    fallback_used = False

    def _llm_progress(event: str, payload: dict[str, Any]):
        if event == 'skip':
            reason = payload.get('reason', 'unknown')
            llm_stats['skipped'] = reason
            console.log(f'LLM relevance filter skipped ({reason}).')
        elif event == 'start':
            llm_stats['total'] = payload.get('total', 0)
            console.log('Running LLM relevance filter...')
        elif event == 'item':
            idx = payload.get('index', 0)
            total = payload.get('total', 0)
            console.log(f'LLM filter reviewing result {idx} of {total}...')
        elif event == 'done':
            llm_stats['kept'] = payload.get('kept', 0)
            llm_stats.setdefault('total', payload.get('total', 0))
            console.log('LLM relevance filter complete.')

    callback = _llm_progress

    with console.status(
        f'[cyan]Searching {repo} for related pull requests...[/]', spinner='dots'
    ):
        results = searcher.search_intent(
            repo,
            intent,
            limit=limit,
            include_diff=full,
            progress_callback=callback,
        )

    fallback_used = any(item.get('llm_fallback') for item in results)
    console.log(f'Found {len(results)} matching pull request(s).')
    kept = llm_stats.get('kept')
    total = llm_stats.get('total', len(results))
    if 'skipped' in llm_stats:
        console.log(f"LLM relevance filter skipped ({llm_stats['skipped']}).")
    elif kept is not None:
        console.log(f'LLM relevance filter kept {kept} of {total} results.')
        if kept == 0 and total:
            fallback_used = True
    elif fallback_used:
        console.log('LLM relevance filter returned no matches; falling back to top result.')

    if fallback_used:
        console.print('[yellow]No matches passed the LLM filter; showing top raw result instead.[/]')

    for idx, item in enumerate(results, start=1):
        console.log(f'Preparing result {idx} of {len(results)}...')
        details = _resolve_details(item, fetch_diff=full)
        if not details:
            continue

        pr_title = details.get('title') or '(no title)'
        pr_number = details.get('number') or '?'
        pr_url = item.get('url')
        score = item.get('score')
        header = f"Result {idx}: PR #{pr_number} - {pr_title}"
        if isinstance(score, (int, float)):
            header += f" (score: {score:.3f})"
        console.rule(header)
        if pr_url:
            console.print(f"[link={pr_url}]{pr_url}[/link]")

        console.print(details.get('body') or '(no description)')
        console.print()

        if full:
            _render_diff_hunks(details)


def _resolve_details(item: dict, fetch_diff: bool):
    details = item.get('details')
    if details:
        if fetch_diff or details.get('files') is not None:
            return details
        # Strip diff data when not requested
        filtered = {k: v for k, v in details.items() if k != 'files'}
        if 'body' not in filtered:
            filtered['body'] = item.get('document')
        return filtered
    try:
        if fetch_diff:
            console.log(f"Fetching PR details from GitHub for {item.get('url')}")
            return github_client.fetch_pr_details(item['url'])
        console.log(f"Using cached metadata for {item.get('url')} (no diff requested).")
        return {
            'title': item.get('title'),
            'number': item.get('number'),
            'body': item.get('document'),
        }
    except github_client.GitHubAPIError as exc:  # pragma: no cover - CLI only
        console.print(f'[red]Failed to fetch PR details:[/] {exc}')
        return None
    except Exception as exc:  # pragma: no cover - defensive guard
        console.print(f'[red]Unexpected error fetching PR details:[/] {exc}')
        return None


def _render_diff_hunks(details: dict) -> None:
    console.log(f"Rendering diff hunks for PR #{details.get('number')}...")
    files = details.get('files') or []
    if not files:
        console.print('[yellow]No diff data available for this PR.[/]')
        return

    for file in files:
        filename = file.get('filename', '(unknown file)')
        patch = file.get('patch')
        console.print(f'[bold]{filename}[/bold]')
        if patch:
            syntax = Syntax(patch, 'diff', theme='ansi_dark', word_wrap=True)
            console.print(syntax)
        else:
            console.print('[dim](no textual diff available)[/]')
        console.print()


@app.command()
def show(
    url: str = typer.Argument(..., help="Full HTTPS URL to a GitHub pull request."),
) -> None:
    """Show details for a pull request."""
    details = github_client.fetch_pr_details(url)
    console.print(f"[bold]{details.get('title')}[/bold] ({details.get('html_url')})")
    console.print(f"State: {details.get('state')}, merged at: {details.get('merged_at')}\n")
    console.print(details.get("body") or "(no description)")

    files = details.get("files") or []
    if files:
        table = Table(show_header=True, header_style="bold green")
        table.add_column("Filename")
        table.add_column("Changes", justify="right")
        table.add_column("Status")
        for item in files:
            table.add_row(
                item.get("filename", "?"),
                str(item.get("changes", "")),
                item.get("status", ""),
            )
        console.print(table)


def main() -> None:
    app()


if __name__ == "__main__":
    main()


__all__ = ["app", "main"]
