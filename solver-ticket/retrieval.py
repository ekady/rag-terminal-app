"""Hybrid retrieval: vector similarity + BM25-style keyword (tsvector) in SQL.

Tickets are full of exact terms ("E-4102", "payments-svc") that embeddings smear,
so both signals are combined per query:
    score = W_VECTOR * cosine + W_KEYWORD * kw_norm + exact-term bonus
"""

import re

from embeddings import get_embedding
from .db import get_connection
from .models import Conflict, RetrievedHit
from .settings import Settings

_DOC_SQL = """
SELECT id, doc_title, section, kind, content, parent_content, created_at::text,
       %(w_vec)s * (1 - (embedding <=> %(emb)s::vector))
       + %(w_kw)s * (ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s))
                     / (ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s)) + 1.0))
       + (CASE WHEN content ILIKE %(pat)s THEN %(bonus)s ELSE 0 END)
       + (CASE WHEN (coalesce(doc_title,'') || ' ' || coalesce(section,'') || ' '
                   || content) ~ %(codes)s
               THEN %(code_bonus)s ELSE 0 END) AS score
FROM doc_chunks
ORDER BY score DESC
LIMIT %(k)s
"""

_NOTE_SQL = """
SELECT id, content, tags::text, status, supersedes_id, created_at::text,
       %(w_vec)s * (1 - (embedding <=> %(emb)s::vector))
       + %(w_kw)s * (ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s))
                     / (ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s)) + 1.0))
       + (CASE WHEN content ILIKE %(pat)s THEN %(bonus)s ELSE 0 END)
       + (CASE WHEN (content || ' ' || coalesce(array_to_string(tags, ' '), ''))
                    ~ %(codes)s
               THEN %(code_bonus)s ELSE 0 END) AS score
FROM notes
WHERE status = 'active'
ORDER BY score DESC
LIMIT %(k)s
"""

_TICKET_SQL = """
SELECT id, coalesce(external_id, 'ticket#' || id) AS ext, raw_text, created_at::text,
       %(w_vec)s * (1 - (embedding <=> %(emb)s::vector))
       + %(w_kw)s * (ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s))
                     / (ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s)) + 1.0))
       + (CASE WHEN raw_text ILIKE %(pat)s THEN %(bonus)s ELSE 0 END)
       + (CASE WHEN raw_text ~ %(codes)s THEN %(code_bonus)s ELSE 0 END) AS score
FROM tickets
ORDER BY score DESC
LIMIT %(k)s
"""

_NOTE_CONFLICT_SQL = """
SELECT id, content, status,
       1 - (embedding <=> %(emb)s::vector) AS similarity
FROM notes
WHERE status = 'active'
ORDER BY similarity DESC
LIMIT %(k)s
"""

_DOC_CONFLICT_SQL = """
SELECT doc_title, section, kind, content,
       1 - (embedding <=> %(emb)s::vector) AS similarity
FROM doc_chunks
ORDER BY similarity DESC
LIMIT %(k)s
"""

# Same distinctive term (error code, internal id) ⇒ worth showing the human even
# when cosine similarity is below the dedupe threshold — contradictions often
# score lower than near-duplicates.
_TERM_MATCH_SQL = """
SELECT id, content, status,
       1 - (embedding <=> %(emb)s::vector) AS similarity
FROM notes
WHERE status = 'active'
  AND (content || ' ' || coalesce(array_to_string(tags, ' '), '')) ~ %(terms)s
"""

_DOC_TERM_MATCH_SQL = """
SELECT doc_title, section, kind, content,
       1 - (embedding <=> %(emb)s::vector) AS similarity
FROM doc_chunks
WHERE content ~ %(terms)s
"""

ERROR_CODE_RE = re.compile(r"\b[A-Z][A-Z0-9]{0,7}-\d{2,7}\b")


def _terms_pattern(text: str) -> str | None:
    codes = sorted(set(ERROR_CODE_RE.findall(text)))
    if not codes:
        return None
    return "|".join(re.escape(c) for c in codes[:5])


def _params(query: str, embedding: list[float], top_k: int) -> dict:
    # None -> SQL NULL -> CASE ... ELSE 0 (regex never evaluated against rows)
    codes = _terms_pattern(query)
    return {
        "q": query,
        "emb": embedding,
        "pat": "%"
        + query.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        + "%",
        "codes": codes,
        "code_bonus": Settings.CODE_BONUS,
        "k": top_k,
        "w_vec": Settings.W_VECTOR,
        "w_kw": Settings.W_KEYWORD,
        "bonus": Settings.EXACT_BONUS,
    }


def search_docs(query: str, embedding: list[float], top_k: int = Settings.TOP_K) -> list[RetrievedHit]:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_DOC_SQL, _params(query, embedding, top_k))
    hits = [_row_to_hit(_DOC_SQL, r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return hits


def search_notes(query: str, embedding: list[float], top_k: int = Settings.TOP_K) -> list[RetrievedHit]:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_NOTE_SQL, _params(query, embedding, top_k))
    hits = [_row_to_hit(_NOTE_SQL, r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return hits


def search_tickets(query: str, embedding: list[float], top_k: int = Settings.TOP_K) -> list[RetrievedHit]:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_TICKET_SQL, _params(query, embedding, top_k))
    hits = [_row_to_hit(_TICKET_SQL, r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return hits


def retrieve(queries: list[str], top_k: int = Settings.TOP_K) -> list[RetrievedHit]:
    """Run every query against all three stores, keep each row's best score,
    and return up to top_k hits per store so no source crowds out the others."""
    if not queries:
        return []
    conn = get_connection()
    per_store: dict[str, dict[int, RetrievedHit]] = {"doc": {}, "note": {}, "past_ticket": {}}
    cur = conn.cursor()
    try:
        for query in queries:
            embedding = get_embedding(query)
            for table_sql in (_DOC_SQL, _NOTE_SQL, _TICKET_SQL):
                cur.execute(table_sql, _params(query, embedding, top_k * 3))
                for row in cur.fetchall():
                    hit = _row_to_hit(table_sql, row)
                    bucket = per_store[hit.source]
                    prev = bucket.get(hit.row_id)
                    if prev is None or hit.score > prev.score:
                        bucket[hit.row_id] = hit
    finally:
        cur.close()
        conn.close()

    out: list[RetrievedHit] = []
    for bucket in per_store.values():
        out.extend(sorted(bucket.values(), key=lambda h: h.score, reverse=True)[:top_k])
    out.sort(key=lambda h: h.score, reverse=True)
    return out


def _row_to_hit(table_sql: str, row) -> RetrievedHit:
    if table_sql is _DOC_SQL:
        return RetrievedHit(
            source="doc", ref=_doc_ref(row[1], row[2]), content=row[4],
            score=min(1.0, float(row[7])), section=row[2], kind=row[3],
            parent_content=row[5], row_id=row[0], created_at=row[6],
        )
    if table_sql is _NOTE_SQL:
        return RetrievedHit(
            source="note", ref=f"note#{row[0]}", content=row[1],
            score=min(1.0, float(row[6])), row_id=row[0], status=row[3],
            supersedes_id=row[4], created_at=row[5],
        )
    return RetrievedHit(
        source="past_ticket", ref=row[1], content=row[2],
        score=min(1.0, float(row[4])), row_id=row[0], created_at=row[3],
    )


def _doc_ref(title: str, section: str | None) -> str:
    return f"{title} § {section}" if section else title


def find_note_conflicts(content: str, top_k: int = 5) -> list[Conflict]:
    embedding = get_embedding(content)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_NOTE_CONFLICT_SQL, {"emb": embedding, "k": top_k})
    conflicts = {
        r[0]: Conflict(id=r[0], content=r[1], similarity=round(float(r[3]), 4), status=r[2])
        for r in cur.fetchall()
        if float(r[3]) >= Settings.NOTE_CONFLICT_THRESHOLD
    }

    pattern = _terms_pattern(content)
    if pattern:
        cur.execute(_TERM_MATCH_SQL, {"emb": embedding, "terms": pattern})
        for r in cur.fetchall():
            if r[0] not in conflicts:
                conflicts[r[0]] = Conflict(
                    id=r[0], content=r[1], similarity=round(float(r[3]), 4), status=r[2]
                )

    cur.close()
    conn.close()
    return sorted(conflicts.values(), key=lambda c: c.similarity, reverse=True)


def find_doc_conflicts(content: str, top_k: int = 3) -> list[dict]:
    """Docs a proposed note may contradict: near-duplicates by vector, plus any
    doc mentioning the same error code — surfaced so the human reads both."""
    embedding = get_embedding(content)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_DOC_CONFLICT_SQL, {"emb": embedding, "k": top_k})
    rows: dict[str, dict] = {}
    for r in cur.fetchall():
        if float(r[4]) >= Settings.NOTE_CONFLICT_THRESHOLD:
            rows[r[3]] = {
                "ref": _doc_ref(r[0], r[1]), "kind": r[2], "content": r[3],
                "similarity": round(float(r[4]), 4),
            }

    pattern = _terms_pattern(content)
    if pattern:
        cur.execute(_DOC_TERM_MATCH_SQL, {"emb": embedding, "terms": pattern})
        for r in cur.fetchall():
            rows.setdefault(r[3], {
                "ref": _doc_ref(r[0], r[1]), "kind": r[2], "content": r[3],
                "similarity": round(float(r[4]), 4),
            })

    cur.close()
    conn.close()
    out = sorted(rows.values(), key=lambda r: r["similarity"], reverse=True)
    return out[: top_k * 2]


def last_ticket_id() -> int | None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM tickets ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row[0] if row else None


def set_feedback(ticket_id: int, feedback: str) -> bool:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE tickets SET user_feedback = %s WHERE id = %s",
        (feedback, ticket_id),
    )
    updated = cur.rowcount
    conn.commit()
    cur.close()
    conn.close()
    return bool(updated)
