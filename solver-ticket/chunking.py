"""Header-aware, fence-preserving chunking.

Rules:
- Markdown is split on ATX headers so every chunk carries its section path.
- Fenced ```mermaid / ```sql / ```code blocks are atomic: never split, stored whole.
- Everything else is recursively split with overlap.
- Each chunk keeps a truncated copy of its section body as parent context
  (parent-child retrieval without a second table).
"""

import hashlib
import re
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .settings import Settings

HEADER_RE = re.compile(r"^(#{1,6})\s+(.*)$")
FENCE_RE = re.compile(r"```([A-Za-z0-9_+#.-]*)[ \t]*\r?\n(.*?)(?:\r?\n)?```", re.DOTALL)
SQL_START_RE = re.compile(
    r"^\s*(select|with|insert|update|delete|create|alter|drop|truncate|begin|commit|"
    r"grant|comment|analyze|vacuum)\b",
    re.IGNORECASE,
)
SQL_EXTENSIONS = {".sql"}
CODE_LANGS = {"python", "py", "javascript", "js", "typescript", "ts", "bash", "sh",
              "shell", "json", "yaml", "yml", "xml", "html", "css", "go", "java",
              "rust", "c", "cpp", "text", "plain", "diff", "dockerfile"}


@dataclass
class Chunk:
    doc_title: str
    section: str | None
    kind: str            # text | mermaid | sql | code
    content: str
    parent_content: str | None


def _split_markdown_sections(text: str) -> list[tuple[str, str]]:
    """Return [(section_path, body)] where section_path is 'Top > Sub'."""
    stack: list[tuple[int, str]] = []
    current: list[str] = []
    sections: list[tuple[str, str]] = []
    in_fence = False

    def flush() -> None:
        body = "\n".join(current).strip()
        if body:
            sections.append((" > ".join(t for _, t in stack), body))

    for line in text.splitlines():
        # a '# comment' inside a code fence is not a header — track fence state
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            current.append(line)
            continue
        m = HEADER_RE.match(line)
        if m and not in_fence:
            flush()
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2).strip()))
            current = []
        else:
            current.append(line)
    flush()
    return sections


def _classify_fence(lang: str, body: str) -> str:
    lang = (lang or "").lower()
    if lang in ("mermaid", "mmd"):
        return "mermaid"
    if lang in ("sql", "mysql", "postgres", "psql", "plsql", "sqlite"):
        return "sql"
    if not lang and SQL_START_RE.match(body):
        return "sql"
    if lang in CODE_LANGS or lang:
        return "code"
    return "text"


def _parent(body: str) -> str | None:
    body = body.strip()
    if not body:
        return None
    if len(body) <= Settings.PARENT_MAX_CHARS:
        return body
    return body[: Settings.PARENT_MAX_CHARS] + "\n…(section truncated)"


def _split_prose(text: str) -> list[str]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=Settings.CHUNK_SIZE,
        chunk_overlap=Settings.CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return [c for c in splitter.split_text(text) if c.strip()]


def _split_sql_statements(text: str) -> list[str]:
    parts, buf = [], []
    for line in text.splitlines():
        buf.append(line)
        if line.rstrip().endswith(";"):
            parts.append("\n".join(buf).strip())
            buf = []
    tail = "\n".join(buf).strip()
    if tail:
        parts.append(tail)
    statements = [p for p in parts if p]
    if not statements and text.strip():
        statements = [text.strip()]

    out: list[str] = []
    for stmt in statements:
        if len(stmt) <= Settings.CHUNK_SIZE:
            out.append(stmt)
        else:
            out.extend(_split_prose(stmt))
    return out


def split_document(text: str, filename: str) -> list[Chunk]:
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    is_markdown = ext in (".md", ".markdown")

    if ext in SQL_EXTENSIONS:
        sections = [("", text)]
    elif is_markdown:
        sections = _split_markdown_sections(text)
    else:
        sections = [("", text)]

    chunks: list[Chunk] = []
    for section, body in sections:
        parent = _parent(body)

        if ext in SQL_EXTENSIONS:
            for stmt in _split_sql_statements(body):
                chunks.append(Chunk(filename, section or None, "sql", stmt, parent))
            continue

        pos = 0
        for m in FENCE_RE.finditer(body):
            prose = body[pos : m.start()]
            chunks.extend(_text_chunks(filename, section, prose, parent))
            fence_text = m.group(0).strip()
            kind = _classify_fence(m.group(1), m.group(2))
            chunks.append(Chunk(filename, section or None, kind, fence_text, parent))
            pos = m.end()
        chunks.extend(_text_chunks(filename, section, body[pos:], parent))

    return chunks


def _text_chunks(filename: str, section: str, text: str, parent: str | None) -> list[Chunk]:
    return [
        Chunk(filename, section or None, "text", c, parent)
        for c in _split_prose(text)
    ]


def content_hash(chunk: Chunk) -> str:
    payload = f"{chunk.kind}\x00{chunk.section or ''}\x00{chunk.content}".encode()
    return hashlib.sha256(payload).hexdigest()
