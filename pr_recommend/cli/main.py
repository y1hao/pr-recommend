"""Typer-based command line interface for pr_recommend."""
from __future__ import annotations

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
    include_diff: bool = typer.Option(
        False,
        "--include-diff",
        help="Fetch full PR details for each match (slower).",
    ),
) -> None:
    """Search for pull requests similar to an intent string."""
    results = searcher.search_intent(repo, intent, limit=limit, include_diff=include_diff)

    if not results:
        console.print("No matching pull requests found.")
        raise typer.Exit(code=0)

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("Rank", justify="right")
    table.add_column("Title")
    table.add_column("Score", justify="right")
    table.add_column("URL")

    for idx, item in enumerate(results, start=1):
        score = item.get("score")
        score_display = f"{score:.3f}" if isinstance(score, (int, float)) else "-"
        table.add_row(str(idx), item.get("title") or "(no title)", score_display, item["url"])

    console.print(table)

    if include_diff:
        for item in results:
            details = item.get("details")
            if not details:
                continue
            console.rule(f"PR #{details.get('number')} - {details.get('title')}")
            console.print(details.get("body") or "(no description)")

    _render_top_diff(results, include_diff=include_diff)


def _render_top_diff(results, include_diff=False):
    if not results:
        return

    top = results[0]
    details = top.get('details') if include_diff else None

    if not details:
        try:
            details = github_client.fetch_pr_details(top['url'])
        except github_client.GitHubAPIError as exc:  # pragma: no cover - CLI only
            console.print(f'[red]Failed to fetch diff for top result:[/] {exc}')
            return
        except Exception as exc:  # pragma: no cover - defensive guard
            console.print(f'[red]Unexpected error fetching diff:[/] {exc}')
            return

    if not details:
        return

    files = details.get('files') or []
    console.rule(f"Top Match Diff - PR #{details.get('number')} - {details.get('title')}")

    if not files:
        console.print('[yellow]No diff data available for the top result.[/]')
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
