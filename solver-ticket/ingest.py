"""Ingest documentation into the doc_chunks store.

    python3 -m solver-ticket.ingest <file-or-dir> [--reset]

Re-ingesting a file is idempotent: chunks whose content_hash already exists for
that file are skipped, and chunks that disappeared from the file are deleted.
"""

import argparse
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

from embeddings import get_embeddings_batch

from .chunking import Chunk, content_hash, split_document
from .db import get_connection, init_db, reset_db

console = Console()

TEXT_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".sql", ".mermaid", ".mmd", ".py", ".js", ".ts",
    ".json", ".yaml", ".yml", ".toml", ".sh", ".java", ".go", ".rs", ".csv",
    ".xml", ".log", ".html", ".css", ".rb", ".php", ".r", ".scala", ".kt",
}

EMBED_BATCH = 64


def collect_files(path: str) -> list[str]:
    path = os.path.abspath(path)
    if os.path.isfile(path):
        return [path]
    files = []
    for root, _, filenames in os.walk(path):
        for name in sorted(filenames):
            if Path(name).suffix.lower() in TEXT_EXTENSIONS:
                files.append(os.path.join(root, name))
    return files


def _embed_batched(texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        out.extend(get_embeddings_batch(texts[i : i + EMBED_BATCH]))
    return out


def ingest_file(conn, filepath: str) -> tuple[int, int]:
    """Returns (chunks_total, chunks_newly_embedded)."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read()
    except OSError as exc:
        console.print(f"  [red]Cannot read {filepath}: {exc}[/red]")
        return 0, 0
    if not text.strip():
        return 0, 0

    chunks = split_document(text, os.path.basename(filepath))
    if not chunks:
        return 0, 0

    cur = conn.cursor()
    cur.execute("SELECT content_hash FROM doc_chunks WHERE source_path = %s", (filepath,))
    existing = {row[0] for row in cur.fetchall()}

    fresh: list[Chunk] = []
    fresh_hashes: set[str] = set()
    for chunk in chunks:
        h = content_hash(chunk)
        if h in existing or h in fresh_hashes:
            continue
        fresh_hashes.add(h)
        fresh.append(chunk)

    if fresh:
        embeddings = _embed_batched([c.content for c in fresh])
    else:
        embeddings = []

    with_hashes = [content_hash(c) for c in chunks]
    if with_hashes:
        cur.execute(
            "DELETE FROM doc_chunks WHERE source_path = %s AND NOT (content_hash = ANY(%s))",
            (filepath, with_hashes),
        )
    else:
        cur.execute("DELETE FROM doc_chunks WHERE source_path = %s", (filepath,))

    for chunk, h, emb in zip(fresh, [content_hash(c) for c in fresh], embeddings):
        cur.execute(
            """
            INSERT INTO doc_chunks
                (source_path, doc_title, section, kind, content, parent_content, content_hash, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (filepath, chunk.doc_title, chunk.section, chunk.kind,
             chunk.content, chunk.parent_content, h, emb),
        )
    conn.commit()
    cur.close()
    return len(chunks), len(fresh)


def run_ingest(path: str, do_reset: bool = False) -> None:
    console.print(Panel("📥 [bold]solver-ticket ingester[/bold]", style="blue"))
    if do_reset:
        reset_db()
        console.print("[yellow]Schema reset (doc_chunks, notes, tickets).[/yellow]")
    else:
        init_db()

    files = collect_files(path)
    if not files:
        console.print(f"[red]No supported files found at {path}[/red]")
        return

    total = new_total = 0
    per_file: list[tuple[str, int, int]] = []

    with Progress(
        SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
        BarColumn(), TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Ingesting...", total=len(files))
        conn = get_connection()
        for filepath in files:
            progress.update(task, description=f"Ingesting {os.path.basename(filepath)}...")
            count, new = ingest_file(conn, filepath)
            total += count
            new_total += new
            per_file.append((os.path.basename(filepath), count, new))
            progress.advance(task)
        conn.close()

    table = Table(title="Ingestion Summary")
    table.add_column("File", style="cyan")
    table.add_column("Chunks", justify="right")
    table.add_column("New", justify="right", style="green")
    for name, count, new in per_file:
        table.add_row(name, str(count), str(new))
    table.add_row("[bold]Total[/bold]", str(total), str(new_total))
    console.print(table)
    console.print(f"[green]✓ {total} chunks ({new_total} newly embedded).[/green]")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest docs into solver-ticket")
    parser.add_argument("path", help="file or directory to ingest")
    parser.add_argument("--reset", action="store_true", help="drop and recreate schema")
    args = parser.parse_args(argv)

    try:
        run_ingest(args.path, args.reset)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        console.print(f"[red]Ingestion failed: {exc}[/red]")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
