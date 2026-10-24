"""solver-ticket terminal REPL.

    python3 -m solver-ticket.app

Commands:
  /ticket            paste a ticket (finish with /send)
  /remember <fact>   propose an atomic note (nothing saved until you confirm)
  /explain           paste a mermaid/SQL block to explain (finish with /send)
  /ingest <path>     index documentation
  /notes | /tickets  inspect the knowledge base
  /feedback <good|partial|wrong>   grade the last analysis
  /sources           toggle evidence/trace display
  /help /clear /quit
"""

import re
import sys
from datetime import datetime

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.theme import Theme

from langgraph.types import Command

from .db import get_connection, init_db
from .graph import graph, new_thread_id
from .ingest import run_ingest
from .models import TicketAnalysis
from .retrieval import last_ticket_id, set_feedback

custom_theme = Theme({
    "info": "cyan", "warning": "yellow", "error": "red bold", "success": "green",
    "user": "bold magenta", "assistant": "bold blue", "dim": "dim",
})
console = Console(theme=custom_theme)

FENCE_RE = re.compile(r"```([A-Za-z0-9_+#.-]*)[ \t]*\r?\n(.*?)```", re.DOTALL)
PRIORITY_STYLE = {
    "critical": "bold red", "high": "yellow", "medium": "cyan", "low": "dim",
}

HELP = """
[bold]Commands:[/bold]
  [cyan]/ticket[/cyan] <hint>   Paste a ticket → structured analysis (end paste with [cyan]/send[/cyan])
  [cyan]/ask[/cyan] <question>  Ask a question about docs/notes/past tickets
  [cyan]/remember[/cyan] <fact> Teach it something (confirm before it is saved)
  [cyan]/explain[/cyan]          Paste a mermaid or SQL block → explanation (end with [cyan]/send[/cyan])
  [cyan]/ingest[/cyan] <path>    Index documentation files
  [cyan]/notes[/cyan]            List active notes
  [cyan]/tickets[/cyan]          List stored ticket analyses
  [cyan]/feedback[/cyan] <good|partial|wrong>   Grade the last analysis
  [cyan]/sources[/cyan]          Toggle evidence + trace display
  [cyan]/help[/cyan] [cyan]/clear[/cyan] [cyan]/quit[/cyan]

Pasting a message containing a ```mermaid or ```sql fence explains it automatically.
Anything else is routed to ticket analysis or Q&A automatically.
"""


def banner() -> None:
    console.print()
    console.print(Panel(
        "[bold blue]🎫 solver-ticket[/bold blue]\n"
        "[dim]Paste a ticket → triage it. Ask a question → cited answer.\n"
        "Type /help for commands[/dim]",
        style="blue", padding=(1, 2),
    ))
    console.print()


# ── input helpers ────────────────────────────────────────────────────────────


def read_paste(header: str) -> str | None:
    console.print(header)
    console.print("[dim]  end with /send  ·  /cancel to abort[/dim]")
    lines: list[str] = []
    while True:
        try:
            line = console.input("  ")
        except (KeyboardInterrupt, EOFError):
            console.print("[warning]\nCancelled.[/warning]")
            return None
        stripped = line.strip()
        if stripped == "/send":
            break
        if stripped == "/cancel":
            console.print("[warning]Cancelled.[/warning]")
            return None
        lines.append(line)
    text = "\n".join(lines).strip()
    if not text:
        console.print("[warning]Empty — nothing to do.[/warning]")
        return None
    return text


# ── rendering ────────────────────────────────────────────────────────────────


def render_evidence(hits: list[dict], title: str = "🔍 Evidence") -> None:
    if not hits:
        console.print("[warning]No evidence retrieved from the knowledge base.[/warning]")
        return
    table = Table(title=title, show_lines=False)
    table.add_column("#", width=3, style="dim")
    table.add_column("Source", style="cyan")
    table.add_column("Ref", style="green")
    table.add_column("Kind", style="magenta")
    table.add_column("Score", justify="right", style="yellow")
    for i, h in enumerate(hits, 1):
        table.add_row(
            str(i), h["source"], h["ref"], h.get("kind") or "-",
            f"{h['score']:.3f}",
        )
    console.print(table)


def render_analysis(state: dict) -> None:
    analysis = TicketAnalysis(**state["analysis"])
    console.print(Panel(Markdown(analysis.summary), title="Summary", border_style="blue"))

    meta = Table(show_header=False, box=None, padding=(0, 2))
    meta.add_column(style="bold")
    meta.add_column()
    meta.add_row("Category", analysis.category)
    meta.add_row(
        "Priority",
        f"[{PRIORITY_STYLE[analysis.suggested_priority]}]{analysis.suggested_priority.upper()}[/{PRIORITY_STYLE[analysis.suggested_priority]}]",
    )
    meta.add_row("Confidence", analysis.confidence)
    console.print(meta)

    console.print(Panel(Markdown(f"**Probable cause:** {analysis.probable_cause}"),
                        title="Probable cause", border_style="yellow"))

    if analysis.suggested_steps:
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(analysis.suggested_steps, 1))
        console.print(Panel(Markdown(steps), title="Suggested steps", border_style="green"))

    if analysis.evidence:
        table = Table(title="📎 Evidence used", show_lines=True)
        table.add_column("Source", style="cyan", width=12)
        table.add_column("Ref", style="green")
        table.add_column("Why relevant", style="dim")
        for e in analysis.evidence:
            table.add_row(e.source, e.ref, e.why_relevant)
        console.print(table)
    else:
        console.print("[warning]not found in knowledge base[/warning]")

    if analysis.missing_info:
        items = "\n".join(f"- {q}" for q in analysis.missing_info)
        console.print(Panel(Markdown(items), title="❓ Missing info — ask the reporter",
                            border_style="magenta"))

    if analysis.draft_reply:
        console.print(Panel(Markdown(analysis.draft_reply), title="✉️  Draft reply",
                            border_style="blue"))

    console.print(f"[dim]ticket#{state.get('ticket_id')} stored · "
                  f"queries: {', '.join(state.get('queries') or [])}[/dim]")


def render_confirm(payload: dict) -> None:
    console.print(Panel(Markdown(payload["proposed"]),
                        title="📝 Proposed note (nothing saved yet)",
                        border_style="yellow"))
    if payload.get("tags"):
        console.print(f"[dim]tags: {', '.join(payload['tags'])}[/dim]")

    existing = payload.get("similar_existing") or []
    if existing:
        table = Table(title="⚠️  Similar existing notes", show_lines=True)
        table.add_column("ID", style="cyan", width=6)
        table.add_column("Similarity", style="yellow", justify="right")
        table.add_column("Content", style="dim")
        for c in existing:
            table.add_row(str(c["id"]), f"{c['similarity']:.3f}", c["content"])
        console.print(table)

    for doc in payload.get("similar_docs") or []:
        console.print(f"[warning]⚠ doc conflict[/warning] [dim]{doc['ref']} "
                      f"(similarity {doc['similarity']:.3f}) — a note cannot replace "
                      f"documentation; read both before saving.[/dim]")

    console.print("[bold]Choose:[/bold] [cyan]save[/cyan] · "
                  + " · ".join(f"[cyan]{o}[/cyan]" for o in payload["options"]
                               if o.startswith("replace"))
                  + " · [cyan]edit <new text>[/cyan] · [cyan]cancel[/cyan]")


def render_notes(rows: list[tuple], show_all: bool) -> None:
    if not rows:
        console.print("[dim]No notes yet. Use /remember <fact>.[/dim]")
        return
    table = Table(title="📒 Notes", show_lines=True)
    table.add_column("ID", style="cyan", width=6)
    table.add_column("Status", style="magenta", width=11)
    table.add_column("Tags", style="yellow", width=20)
    table.add_column("Content")
    table.add_column("Created", style="dim", width=19)
    for rid, status, tags, content, created in rows:
        shown = content if len(content) <= 140 else content[:140] + "…"
        table.add_row(str(rid), status, ", ".join(tags or []), shown,
                      str(created)[:19])
    console.print(table)
    if not show_all:
        console.print("[dim]/notes --all to include superseded[/dim]")


def render_tickets(rows: list[tuple]) -> None:
    if not rows:
        console.print("[dim]No tickets analyzed yet.[/dim]")
        return
    table = Table(title="🎫 Tickets", show_lines=True)
    table.add_column("ID", style="cyan", width=5)
    table.add_column("When", style="dim", width=19)
    table.add_column("Priority", width=9)
    table.add_column("Summary")
    table.add_column("Feedback", style="yellow", width=8)
    for rid, created, analysis, feedback in rows:
        a = analysis or {}
        priority = a.get("suggested_priority", "-")
        style = PRIORITY_STYLE.get(priority, "white")
        table.add_row(str(rid), str(created)[:19],
                      f"[{style}]{priority}[/{style}]",
                      (a.get("summary") or "")[:90], feedback or "-")
    console.print(table)


# ── graph runner ─────────────────────────────────────────────────────────────


def run_graph(initial: dict, show_sources: bool) -> dict:
    config = {"configurable": {"thread_id": new_thread_id()}}
    with console.status("[dim]thinking…[/dim]"):
        state = graph.invoke(initial, config)

    # handle one or more human-in-the-loop confirmations (note saving)
    while True:
        snapshot = graph.get_state(config)
        if not snapshot.next:
            break
        payload = snapshot.tasks[0].interrupts[0].value
        render_confirm(payload)
        try:
            decision = console.input("[user]note >[/user] ").strip()
        except (KeyboardInterrupt, EOFError):
            decision = "cancel"
        if not decision:
            decision = "cancel"
        with console.status("[dim]working…[/dim]"):
            state = graph.invoke(Command(resume=decision), config)

    if show_sources:
        render_evidence(state.get("evidence") or [])

    if state.get("note_result") == "saved":
        console.print(f"[success]✓ saved note#{state.get('saved_note_id')}[/success]")
    elif state.get("note_result") == "replaced":
        replaced = (state.get("decision") or {}).get("id")
        console.print(f"[success]✓ saved note#{state.get('saved_note_id')} "
                      f"and superseded note#{replaced}[/success]")
    elif state.get("note_result") == "cancelled":
        console.print("[dim]note discarded — nothing written.[/dim]")
    return state


# ── main loop ────────────────────────────────────────────────────────────────


def main() -> int:
    banner()
    try:
        newly = init_db()
    except Exception as exc:  # noqa: BLE001
        console.print(f"[error]Database unavailable: {exc}[/error]")
        console.print("[warning]Is Postgres + pgvector running? Check .env.[/warning]")
        return 1
    if newly:
        console.print(f"[dim]schema: applied {len(newly)} migration(s): "
                      f"{', '.join(newly)}[/dim]")

    show_sources = False

    while True:
        try:
            console.print()
            line = console.input("[user]You >[/user] ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Goodbye![/dim]")
            return 0

        if not line:
            continue

        if line.startswith("/"):
            cmd, _, rest = line.partition(" ")
            cmd = cmd.lower()
            rest = rest.strip()

            if cmd in ("/quit", "/exit"):
                console.print("[dim]Goodbye![/dim]")
                return 0
            if cmd == "/help":
                console.print(HELP)
                continue
            if cmd == "/clear":
                console.clear()
                banner()
                continue
            if cmd == "/sources":
                show_sources = not show_sources
                console.print(f"[info]Evidence display: {'ON' if show_sources else 'OFF'}[/info]")
                continue
            if cmd == "/ingest":
                if not rest:
                    console.print("[warning]Usage: /ingest <path>[/warning]")
                    continue
                run_ingest(rest)
                continue
            if cmd == "/notes":
                conn = get_connection()
                cur = conn.cursor()
                show_all = rest == "--all"
                where = "" if show_all else "WHERE status = 'active'"
                cur.execute(
                    f"SELECT id, status, tags, content, created_at FROM notes {where} "
                    "ORDER BY id DESC LIMIT 50"
                )
                rows = cur.fetchall()
                cur.close()
                conn.close()
                render_notes(rows, show_all)
                continue
            if cmd == "/tickets":
                conn = get_connection()
                cur = conn.cursor()
                cur.execute(
                    "SELECT id, created_at, analysis, user_feedback FROM tickets "
                    "ORDER BY id DESC LIMIT 25"
                )
                rows = cur.fetchall()
                cur.close()
                conn.close()
                render_tickets(rows)
                continue
            if cmd == "/feedback":
                fb = rest.lower()
                if fb not in ("good", "partial", "wrong"):
                    console.print("[warning]Usage: /feedback good|partial|wrong[/warning]")
                    continue
                tid = last_ticket_id()
                if tid is None or not set_feedback(tid, fb):
                    console.print("[warning]No ticket to grade.[/warning]")
                else:
                    console.print(f"[success]ticket#{tid} marked {fb}[/success]")
                continue
            if cmd == "/ticket":
                text = read_paste("[bold]Paste the ticket:[/bold]")
                if not text:
                    continue
                if rest:
                    text = rest + "\n" + text
                state = run_graph(
                    {"route": "analyze", "user_message": text,
                     "external_id": datetime.now().strftime("local-%Y%m%d-%H%M%S")},
                    show_sources,
                )
                if state.get("analysis"):
                    render_analysis(state)
                continue
            if cmd == "/ask":
                if not rest:
                    console.print("[warning]Usage: /ask <question>[/warning]")
                    continue
                state = run_graph({"route": "ask", "user_message": rest}, show_sources)
                if state.get("answer"):
                    console.print(Panel(Markdown(state["answer"]), title="Answer",
                                        border_style="blue"))
                continue
            if cmd == "/remember":
                if not rest:
                    text = read_paste("[bold]Type the fact to remember:[/bold]")
                    if not text:
                        continue
                else:
                    text = rest
                run_graph(
                    {"route": "remember", "user_message": text,
                     "source_message_id": f"chat-{datetime.now().strftime('%Y%m%d%H%M%S')}"},
                    show_sources,
                )
                continue
            if cmd == "/explain":
                block = read_paste("[bold]Paste the mermaid / SQL block:[/bold]")
                if not block:
                    continue
                state = run_graph({"route": "explain", "user_message": block,
                                   "language": None}, show_sources)
                if state.get("explanation"):
                    console.print(Panel(Markdown(state["explanation"]),
                                        title="Explanation", border_style="blue"))
                continue

            console.print(f"[warning]Unknown command: {cmd} — try /help[/warning]")
            continue

        # free text: fenced block → explain, otherwise let the router decide
        fence = FENCE_RE.search(line)
        if fence and (fence.group(1) or "").lower() in (
            "mermaid", "mmd", "sql", "mysql", "postgres", "psql", "sqlite"
        ):
            state = run_graph(
                {"route": "explain", "user_message": fence.group(0),
                 "language": fence.group(1)},
                show_sources,
            )
            if state.get("explanation"):
                console.print(Panel(Markdown(state["explanation"]),
                                    title="Explanation", border_style="blue"))
            continue

        with console.status("[dim]routing…[/dim]"):
            state = run_graph({"user_message": line}, show_sources)

        if state.get("route") == "analyze" and state.get("analysis"):
            render_analysis(state)
        elif state.get("answer"):
            console.print(Panel(Markdown(state["answer"]), title="Answer",
                                border_style="blue"))
        else:
            console.print("[warning]Nothing came back — try /help.[/warning]")


if __name__ == "__main__":
    sys.exit(main())
