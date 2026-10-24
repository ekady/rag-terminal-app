"""LangGraph: three paths — analyze a ticket, answer a question, save knowledge.

Security rule (memory design #1): the LLM router can only choose `analyze` or
`ask` (RouteChoice is a Literal). The `remember` path is unreachable from model
output — only the REPL's explicit /remember command can set it — so untrusted
ticket text has no path to the note-write tool.
"""

import json
import uuid
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from embeddings import get_embedding
from .db import get_connection
from . import llm
from .models import ExtractedFacts, RetrievedHit
from .retrieval import find_doc_conflicts, find_note_conflicts, retrieve
from .settings import Settings


class State(TypedDict, total=False):
    route: str                       # analyze | ask | remember | explain
    user_message: str
    language: str | None             # for explain
    external_id: str | None
    source_message_id: str | None    # which chat message created a note
    queries: list[str]
    facts: dict
    evidence: list[dict]
    analysis: dict
    ticket_id: int
    answer: str
    explanation: str
    proposed: dict
    conflicts: list[dict]
    doc_conflicts: list[dict]
    decision: dict
    saved_note_id: int
    note_result: str


# ── nodes ────────────────────────────────────────────────────────────────────


def route_intent(state: State) -> dict:
    if state.get("route") in ("remember", "explain"):
        return {}
    return {"route": llm.route(state["user_message"])}


def extract_facts(state: State) -> dict:
    facts = llm.extract_facts(state["user_message"])
    return {"facts": facts.model_dump()}


def retrieve_evidence(state: State) -> dict:
    route = state["route"]
    if route == "explain":
        queries = [state["user_message"][:400]]
    elif route == "ask":
        queries = [state["user_message"]]
    else:
        queries = list((state.get("facts") or {}).get("queries") or [])
        queries = [q for q in queries if q and q.strip()][: Settings.QUERIES_MAX]
        if not queries:
            queries = [state["user_message"][:200]]

    hits = retrieve(queries)
    raw = (state.get("user_message") or "").strip()
    # never cite the ticket currently being analyzed as a "past ticket"
    hits = [h for h in hits
            if not (h.source == "past_ticket" and h.content.strip() == raw)]
    return {"queries": queries, "evidence": [h.model_dump() for h in hits]}


def analyze_ticket(state: State) -> dict:
    facts = ExtractedFacts(**(state.get("facts") or {}))
    evidence = [RetrievedHit(**h) for h in state.get("evidence", [])]
    analysis = llm.analyze(state["user_message"], facts, evidence)

    # citations must point at evidence we actually retrieved — drop fabricated refs
    allowed = {h.ref for h in evidence}
    analysis.evidence = [e for e in analysis.evidence if e.ref in allowed]

    ticket_id = _save_ticket(
        external_id=state.get("external_id"),
        raw_text=state["user_message"],
        extracted=facts,
        analysis=analysis,
        evidence=evidence,
    )
    return {"analysis": analysis.model_dump(), "ticket_id": ticket_id}


def answer_question(state: State) -> dict:
    evidence = [RetrievedHit(**h) for h in state.get("evidence", [])]
    messages = llm.answer_messages(state["user_message"], evidence)
    return {"answer": "".join(llm.stream(messages))}


def explain_block(state: State) -> dict:
    evidence = [RetrievedHit(**h) for h in state.get("evidence", [])]
    messages = llm.explain_messages(
        state["user_message"], state.get("language") or "", evidence
    )
    return {"explanation": "".join(llm.stream(messages))}


def propose_note(state: State) -> dict:
    decision = state.get("decision") or {}
    if decision.get("action") == "edit" and decision.get("content"):
        message = decision["content"]
    else:
        message = state["user_message"]

    proposed = llm.propose_note(message)
    conflicts = find_note_conflicts(proposed.content)
    doc_conflicts = find_doc_conflicts(proposed.content)
    return {
        "proposed": proposed.model_dump(),
        "conflicts": [c.model_dump() for c in conflicts],
        "doc_conflicts": doc_conflicts,
    }


def confirm_note(state: State) -> dict:
    """LangGraph interrupt: pause until a human approves the exact note."""
    proposed = state["proposed"]
    conflicts = state.get("conflicts") or []
    payload = {
        "proposed": proposed["content"],
        "tags": proposed.get("tags") or [],
        "similar_existing": conflicts,
        "similar_docs": state.get("doc_conflicts") or [],
        "options": ["save"] + [f"replace:{c['id']}" for c in conflicts] + ["edit", "cancel"],
    }
    decision = _parse_decision(interrupt(payload))
    return {"decision": decision}


def commit_note(state: State) -> dict:
    decision = state.get("decision") or {}
    action = decision.get("action")
    if action == "cancel":
        return {"note_result": "cancelled"}

    proposed = state["proposed"]
    supersedes = decision.get("id") if action == "replace" else None

    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO notes (content, tags, status, supersedes_id, source_message_id, embedding)
        VALUES (%s, %s, 'active', %s, %s, %s)
        RETURNING id
        """,
        (
            proposed["content"],
            proposed.get("tags") or [],
            supersedes,
            state.get("source_message_id"),
            get_embedding(proposed["content"]),
        ),
    )
    new_id = cur.fetchone()[0]
    if supersedes:
        cur.execute(
            "UPDATE notes SET status = 'superseded' WHERE id = %s AND status = 'active'",
            (supersedes,),
        )
    conn.commit()
    cur.close()
    conn.close()

    return {"saved_note_id": new_id, "note_result": "replaced" if supersedes else "saved"}


# ── helpers ──────────────────────────────────────────────────────────────────


def _parse_decision(raw) -> dict:
    text = str(raw).strip()
    lowered = text.lower()
    if lowered in ("save", "keep both", "yes", "y"):
        return {"action": "save"}
    if lowered.startswith("replace:"):
        try:
            return {"action": "replace", "id": int(text.split(":", 1)[1].strip())}
        except ValueError:
            return {"action": "cancel"}
    if lowered == "edit":
        return {"action": "edit", "content": None}
    if lowered.startswith("edit "):
        return {"action": "edit", "content": text[5:].strip()}
    return {"action": "cancel"}  # unrecognized input never writes


def _save_ticket(external_id, raw_text, extracted, analysis, evidence) -> int:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tickets (external_id, raw_text, extracted, analysis, retrieved_ids, embedding)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            external_id,
            raw_text,
            extracted.model_dump_json(),
            analysis.model_dump_json(),
            json.dumps(
                [{"source": h.source, "ref": h.ref, "score": h.score} for h in evidence]
            ),
            get_embedding(raw_text),
        ),
    )
    ticket_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return ticket_id


def new_thread_id() -> str:
    return str(uuid.uuid4())


# ── graph ────────────────────────────────────────────────────────────────────


def _build():
    g = StateGraph(State)
    g.add_node("route", route_intent)
    g.add_node("extract_facts", extract_facts)
    g.add_node("retrieve", retrieve_evidence)
    g.add_node("analyze", analyze_ticket)
    g.add_node("answer", answer_question)
    g.add_node("explain", explain_block)
    g.add_node("propose", propose_note)
    g.add_node("confirm", confirm_note)
    g.add_node("commit", commit_note)

    g.set_entry_point("route")

    g.add_conditional_edges(
        "route",
        lambda s: s["route"],
        {
            "analyze": "extract_facts",
            "ask": "retrieve",
            "remember": "propose",
            "explain": "retrieve",
        },
    )
    g.add_edge("extract_facts", "retrieve")
    g.add_conditional_edges(
        "retrieve",
        lambda s: s["route"],
        {"analyze": "analyze", "ask": "answer", "explain": "explain"},
    )
    g.add_edge("analyze", END)
    g.add_edge("answer", END)
    g.add_edge("explain", END)

    g.add_edge("propose", "confirm")
    g.add_conditional_edges(
        "confirm",
        lambda s: (s.get("decision") or {}).get("action", "cancel"),
        {"save": "commit", "replace": "commit", "cancel": "commit", "edit": "propose"},
    )
    g.add_edge("commit", END)

    return g.compile(checkpointer=InMemorySaver())


graph = _build()
