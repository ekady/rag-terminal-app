"""Migration CLI.

    python3 -m solver-ticket.migrate             # apply pending migrations
    python3 -m solver-ticket.migrate --status    # list applied / pending only
"""

import argparse
import sys

from rich.console import Console
from rich.table import Table

from .db import migration_status, run_migrations

console = Console()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="solver-ticket schema migrations")
    parser.add_argument("--status", action="store_true",
                        help="show applied and pending migrations, change nothing")
    args = parser.parse_args(argv)

    try:
        applied, pending = migration_status()
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        console.print(f"[red]Cannot reach database: {exc}[/red]")
        return 1

    if args.status:
        table = Table(title="Schema migrations")
        table.add_column("Version", style="cyan")
        table.add_column("Status")
        for v in applied:
            table.add_row(v, "[green]applied[/green]")
        for v in pending:
            table.add_row(v, "[yellow]pending[/yellow]")
        console.print(table)
        return 0

    if not pending:
        console.print(f"[dim]Up to date — {len(applied)} migration(s) applied.[/dim]")
        return 0

    try:
        newly = run_migrations()
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]{exc}[/red]")
        return 1

    for v in newly:
        console.print(f"[green]✓ applied[/green] {v}")
    console.print(f"[success]{len(newly)} migration(s) applied.[/success]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
