"""All LLM calls and prompts for solver-ticket.

Two rules run through every generation prompt:
  1. Use only the provided evidence — if the knowledge base doesn't cover it,
     say so. Don't guess a root cause.
  2. Cite provenance: [Doc: Runbook §4.2] vs [Note #12, 2026-10-17].
"""

import datetime
from collections.abc import Iterator

from langchain_openai import ChatOpenAI

from config import Config
from .models import ExtractedFacts, ProposedNote, RouteChoice, TicketAnalysis, RetrievedHit
from .settings import Settings

EVIDENCE_CAP_CHARS = 1200


def _model(name: str, temperature: float = 0.0) -> ChatOpenAI:
    return ChatOpenAI(model=name, temperature=temperature, api_key=Config.OPENAI_API_KEY)


# ── intent router ────────────────────────────────────────────────────────────

ROUTE_PROMPT = """Classify the user's message for a support-desk assistant.

"analyze" — the message IS a ticket / bug report / incident description:
symptoms, error messages, what broke, environment, impact.
"ask" — the message is a question about the system, docs, code, or past work.

Respond with the route only."""


def route(message: str) -> str:
    model = _model(Settings.ROUTER_MODEL).with_structured_output(RouteChoice)
    result = model.invoke(
        [{"role": "system", "content": ROUTE_PROMPT},
         {"role": "user", "content": message}]
    )
    return result.route


# ── ticket analysis ──────────────────────────────────────────────────────────

FACTS_PROMPT = """Extract facts from this support ticket.
Pull out symptoms, error codes, component, environment, customer impact,
and build 2-3 SHORT targeted knowledge-base search queries from those facts.

Search queries must be concise keyword-style phrases (not questions), e.g.
"E-4102 checkout expired payment token", "payments-svc 502 upstream timeout".
Never use the raw ticket text as a query."""


def extract_facts(ticket_text: str) -> ExtractedFacts:
    model = _model(Settings.ANALYSIS_MODEL).with_structured_output(ExtractedFacts)
    return model.invoke(
        [{"role": "system", "content": FACTS_PROMPT},
         {"role": "user", "content": ticket_text}]
    )


ANALYSIS_PROMPT = """You are a support-desk triage analyst.

Use only the provided evidence. If the knowledge base doesn't cover it, say so.
Don't guess a root cause — a confident wrong diagnosis is worse than "I don't know".
`probable_cause` should state the cause the evidence supports and cite it; write
"not found in knowledge base" only when the retrieved evidence genuinely doesn't
explain the symptom, and put what's missing in `missing_info`.

Every entry in `evidence` MUST use one of the refs listed under EVIDENCE,
copying the ref exactly. If no evidence applies, `evidence` must be empty.

Cite provenance in `summary`, `probable_cause` and `suggested_steps` as
[Doc: Runbook.md §4.2], [Note #12, 2026-10-17] or [Ticket #881].

suggested_priority guidance:
- critical: production down / data loss / payments failing
- high: major feature broken, workaround painful
- medium: degraded, workaround exists
- low: cosmetic / question / enhancement

TODAY: {today}"""


def analyze(
    ticket_text: str,
    facts: ExtractedFacts,
    evidence: list[RetrievedHit],
) -> TicketAnalysis:
    refs = "\n".join(
        f"- {h.ref}  [{h.source}, score {h.score:.2f}]\n{evidence_block(h)}"
        for h in evidence
    ) or "(empty — nothing retrieved)"

    model = _model(Settings.ANALYSIS_MODEL, temperature=0.1).with_structured_output(
        TicketAnalysis
    )
    user = (
        f"EVIDENCE (from the knowledge base):\n{refs}\n\n"
        f"FACTS EXTRACTED FROM TICKET:\n{facts.model_dump_json(indent=2)}\n\n"
        f"RAW TICKET:\n{ticket_text}"
    )
    return model.invoke(
        [{"role": "system", "content": ANALYSIS_PROMPT.format(today=datetime.date.today().isoformat())},
         {"role": "user", "content": user}]
    )


def evidence_block(hit: RetrievedHit) -> str:
    content = hit.content
    if len(content) > EVIDENCE_CAP_CHARS:
        content = content[:EVIDENCE_CAP_CHARS] + "\n…(truncated)"

    if hit.kind in ("mermaid", "sql", "code"):
        if content.lstrip().startswith("```"):
            return content
        return f"```{hit.kind}\n{content}\n```"

    if hit.parent_content and hit.parent_content.strip() != hit.content.strip():
        parent = hit.parent_content
        if len(parent) > EVIDENCE_CAP_CHARS:
            parent = parent[:EVIDENCE_CAP_CHARS] + "\n…(truncated)"
        return f"[section context]\n{parent}\n\n[retrieved chunk]\n{content}"
    return content


# ── question answering ───────────────────────────────────────────────────────

ANSWER_PROMPT = """You are a support-desk assistant answering a question using ONLY
the provided evidence from the team's knowledge base (docs, notes, past tickets).

Rules:
- Use only the provided evidence. If it doesn't cover the question, say so plainly.
- Cite provenance inline: [Doc: Runbook.md §4.2], [Note #12, 2026-10-17], [Ticket #881].
- If a note and a doc disagree, surface BOTH — never silently pick one.
- If the evidence includes a mermaid diagram or SQL, explain it in plain language.
- Answer in Markdown. Be concise."""


def answer_messages(question: str, evidence: list[RetrievedHit]) -> list[dict]:
    refs = "\n\n".join(
        f"--- {h.ref} [{h.source}, score {h.score:.2f}] ---\n{evidence_block(h)}"
        for h in evidence
    ) or "(no evidence retrieved)"
    return [
        {"role": "system", "content": ANSWER_PROMPT},
        {"role": "user", "content": f"EVIDENCE:\n{refs}\n\nQUESTION: {question}"},
    ]


def stream(messages: list[dict], model_name: str | None = None) -> Iterator[str]:
    model = _model(model_name or Settings.ANALYSIS_MODEL, temperature=0.2)
    for chunk in model.stream(messages):
        if not chunk.content:
            continue
        if isinstance(chunk.content, str):
            yield chunk.content
        else:
            yield "".join(p.get("text", "") for p in chunk.content)


# ── notes (memory) ───────────────────────────────────────────────────────────

NOTE_PROMPT = """Rewrite the user's chat message into ONE atomic, self-contained
knowledge-base note.

Requirements:
- Standalone: no "it", "that service", "this bug" — spell out names.
- Include component/product, the concrete condition, and the fix or meaning.
- Add today's date: "(Confirmed {today})"
- 1-3 short tags: component names, product names, error codes.
- Only restate what the user actually said. Never invent details.
- The note is knowledge for the team, not a task list."""


def propose_note(message: str) -> ProposedNote:
    model = _model(Settings.ANALYSIS_MODEL, temperature=0.2).with_structured_output(
        ProposedNote
    )
    return model.invoke(
        [{"role": "system", "content": NOTE_PROMPT.format(today=datetime.date.today().isoformat())},
         {"role": "user", "content": message}]
    )


# ── mermaid / SQL explanation ────────────────────────────────────────────────

EXPLAIN_PROMPT = """You are explaining a {lang} block to a dev team.

Block:
```{lang}
{block}
```

EVIDENCE from the team knowledge base (may be empty):
{evidence}

Task:
{task}
- Ground it in the evidence where relevant and cite it
  [Doc: Runbook.md §4.2] / [Note #12, date]. If the evidence doesn't cover
  something, say so instead of inventing schema or behavior.
- Output Markdown."""

DIAGRAM_TASK = """- Walk through the nodes and edges, the main data flow, and any
  branches/failure paths. Name each node as the diagram does."""

SQL_TASK = """- Explain what the query does step by step, the tables involved, the
  join/filter logic, likely indexes worth having, and any correctness or
  performance risks (missing WHERE, full scan, unbounded row count)."""

GENERIC_TASK = """- Summarize what this block contains and how it is used."""


def explain_messages(block: str, language: str, evidence: list[RetrievedHit]) -> list[dict]:
    lang = language or _guess_lang(block)
    task = (
        DIAGRAM_TASK if lang == "mermaid"
        else SQL_TASK if lang == "sql"
        else GENERIC_TASK
    )
    refs = "\n\n".join(
        f"--- {h.ref} [{h.source}] ---\n{evidence_block(h)}" for h in evidence
    ) or "(none)"
    return [{
        "role": "user",
        "content": EXPLAIN_PROMPT.format(lang=lang, block=block, task=task, evidence=refs),
    }]


def _guess_lang(block: str) -> str:
    head = block.lstrip()[:60].lower()
    if head.startswith(("flowchart", "graph", "sequencediagram", "classdiagram",
                        "statediagram", "erdiagram", "journey", "gantt", "pie")):
        return "mermaid"
    if head.split(" ", 1)[0] in {
        "select", "with", "insert", "update", "delete", "create", "alter", "drop",
        "begin", "grant",
    }:
        return "sql"
    return "text"
