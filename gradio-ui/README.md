# gradio-ui/

A minimal **web interface** for the same RAG pipeline that powers the terminal app — one Gradio `ChatInterface`, ~20 lines.

## Purpose

Demonstrate that the retrieval + generation logic is *interface-agnostic*. The same `rag.ask_with_memory_and_streaming` generator that streams tokens to a Rich terminal can stream them into a browser chat bubble. No changes to retrieval, chunking, or the LLM call.

## Files

| File | Role |
|------|------|
| `app.py` | Gradio `ChatInterface` wrapping the RAG generator |

## Theory

### UI as a thin adapter

The app does three things and nothing else:

1. `init_db()` — ensure schema exists (same as terminal app).
2. Define a `chat(query, history)` function that **yields** partial answers.
3. Hand that function to `gradio.ChatInterface`.

Every concern — embedding the query, pgvector search, prompt assembly, OpenAI streaming — lives in `rag.py`. This is the practical payoff of separating "pipeline" from "presentation": a terminal app, a Gradio app, a future FastAPI endpoint can all share one brain.

### Generators power streaming

`ask_with_memory_and_streaming` is a Python generator: it `yield`s each token as it arrives from OpenAI. Gradio natively supports generator functions — every `yield` re-renders the chatbot. This gives token-by-token UX with zero polling or WebSocket code.

```python
def chat(query, history):
    full_answer = ""
    for chunk, src in ask_with_memory_and_streaming(query):
        full_answer += chunk
        yield full_answer
```

### Note the swallowed `src`

The generator also yields `sources` (retrieved chunks + similarity scores) in the final yield. The Gradio UI currently discards it (`src` unused) — a deliberate simplification vs. the terminal app's `/sources` toggle. Extending the UI to display citations would just mean accumulating `src` and rendering it under the message.

## What was learned

- **The same generator protocol serves both TUI and web**: Python generators are a uniform streaming interface; any consumer that can iterate can render tokens.
- **Gradio is the fastest path from script to demo**: `ChatInterface(fn=...)` gives history management, markdown rendering, and a shareable URL with almost no code.
- **Keep the brain dumb about the UI**: because `rag.py` never imports Gradio, adding this UI didn't touch retrieval logic — the dependency direction stayed clean.
- **History handling differs per UI**: the terminal app keeps its own `memory` list inside `rag.py`; Gradio passes `history` separately. Unifying those (e.g., threading history explicitly through the RAG function) is a natural next refactor.

## Run it

```bash
python -m gradio-ui.app
# → http://127.0.0.1:7860
```

Index documents first (`python indexer.py documents/`), or the chat will answer "no relevant documents found."
