"""Connection + schema migrations for solver-ticket: three knowledge stores in
one Postgres + pgvector DB.

  doc_chunks — documentation you ingest (high trust, re-ingested wholesale)
  notes      — atomic facts learned in chat (medium trust, edited individually)
  tickets    — past ticket analyses (evidence for similar-ticket search)

Schema changes are versioned SQL files in `solver-ticket/migrations/`, applied
in filename order and recorded in `schema_migrations`. Each file must be
idempotent (`IF NOT EXISTS`) so an existing database can be baselined.
`{{DIM}}` in a migration is replaced with EMBEDDING_DIMENSIONS at run time.

    python3 -m solver-ticket.migrate            # apply pending migrations
    python3 -m solver-ticket.migrate --status   # show applied / pending
"""

from pathlib import Path

import psycopg2
from pgvector.psycopg2 import register_vector

from config import Config

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
DIM_PLACEHOLDER = "{{DIM}}"

# tables owned by solver-ticket (dropped by reset_db)
OWNED_TABLES = ("doc_chunks", "notes", "tickets", "schema_migrations")


def get_connection():
    conn = psycopg2.connect(
        host=Config.POSTGRES_HOST,
        port=Config.POSTGRES_PORT,
        dbname=Config.POSTGRES_DB,
        user=Config.POSTGRES_USER,
        password=Config.POSTGRES_PASSWORD,
    )
    register_vector(conn)
    return conn


def _migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("*.sql"))


def _ensure_journal(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version text PRIMARY KEY,
            applied_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def migration_status() -> tuple[list[str], list[str]]:
    """Returns (applied, pending) migration file names."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        _ensure_journal(cur)
        conn.commit()
        cur.execute("SELECT version FROM schema_migrations")
        applied = {row[0] for row in cur.fetchall()}
    finally:
        cur.close()
        conn.close()

    all_versions = [p.name for p in _migration_files()]
    return (
        [v for v in all_versions if v in applied],
        [v for v in all_versions if v not in applied],
    )


def run_migrations() -> list[str]:
    """Apply pending migrations in order; returns the versions applied."""
    conn = get_connection()
    cur = conn.cursor()
    applied_now: list[str] = []
    try:
        _ensure_journal(cur)
        conn.commit()

        cur.execute("SELECT version FROM schema_migrations")
        already = {row[0] for row in cur.fetchall()}

        for path in _migration_files():
            if path.name in already:
                continue
            sql = path.read_text().replace(DIM_PLACEHOLDER, str(Config.EMBEDDING_DIMENSIONS))
            try:
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s)",
                    (path.name,),
                )
                conn.commit()
            except Exception as exc:
                conn.rollback()
                raise RuntimeError(f"migration {path.name} failed: {exc}") from exc
            applied_now.append(path.name)
    finally:
        cur.close()
        conn.close()
    return applied_now


def init_db() -> list[str]:
    """Ensure schema is current (applies any pending migrations)."""
    return run_migrations()


def reset_db() -> None:
    """Drop solver-ticket's tables (keeps other tables in the database) and
    re-apply all migrations from scratch."""
    conn = get_connection()
    cur = conn.cursor()
    for table in OWNED_TABLES:
        cur.execute(f"DROP TABLE IF EXISTS {table} CASCADE;")
    conn.commit()
    cur.close()
    conn.close()
    run_migrations()
