# Language Buddy

A Gradio chat app where **Pak Budi**, a Bahasa Indonesia tutor, corrects your grammar, explains *why*, and keeps the conversation going — powered almost entirely by **few-shot prompting**.

## Purpose

Show that a carefully engineered system prompt with embedded examples can turn a general LLM into a specialized tutor *without any fine-tuning, RAG, or tools*. The teaching behavior — correction style, correction format, follow-up questions — is encoded in the prompt itself.

## Files

| File | Role |
|------|------|
| `app.py` | System prompt (with 3 few-shot examples), streaming chat logic, Gradio `Blocks` UI |

## Theory

### Few-shot prompting

The heart of this app is the system prompt. Rather than *describing* the tutoring behavior abstractly ("correct grammar and be encouraging"), it includes **three full worked examples** — each a realistic student mistake paired with the exact tutor response style wanted:

| Example | Mistake type | Teaches |
|---------|--------------|---------|
| 1 | Possessive spacing (`teman-teman ku` → `teman-temanku`) | Suffix attachment (`-ku`, `-mu`, `-nya`) |
| 2 | Tense-marker clash (`Besok saya sudah…` → `akan`) | The `sudah / sedang / akan` aspect system |
| 3 | Wrong affix (`beli-an` → `beli` / `membeli`) | Verb vs. noun derivation, `me-` prefix family |

Each example demonstrates the required output format:

- ❌ quoting the error
- ✅ a "Better:" rewrite
- 💡 a grammar explanation
- A follow-up question (in Indonesian, with translation) to force practice

The model copies the *pattern*, not the content. This is the core few-shot insight: **examples are more reliable than instructions** for style/format tasks.

### Persona as system prompt

"Pak Budi, 15 years of experience, warm and encouraging" isn't decoration — it sets tone, register (colloquial vs. formal *baku*), and the pedagogical stance (correct positively, always explain *why*). Persona + examples together constrain behavior far more tightly than either alone.

### Streaming chat with manual state

Unlike `gradio-ui/` (which uses the high-level `ChatInterface`), this app uses Gradio `Blocks` with explicit state handling:

- `add_user_message` appends `{role, content}` to the history list.
- `stream_bot_reply` takes the history, appends an empty assistant message, and updates its `content` as tokens stream in — yielding the updated history on every chunk.
- `_message_text` normalizes content that might be a string *or* a list of content blocks, a common edge case in newer chat formats.

## What was learned

- **Few-shot examples do more than instructions**: showing three concrete ❌→✅ corrections produced more consistent output than any amount of "please correct like this" prose. The examples *are* the specification.
- **The right number of shots is small**: three examples covering distinct error classes (affix, aspect, word order) generalize well — the model doesn't need fifty.
- **Persona + format + follow-up is a complete tutoring loop**: the prompt explicitly requires ending with a question or challenge, which turns a one-shot correction into multi-turn practice. Designing the *conversation dynamics* into the prompt is as important as designing the answer format.
- **Blocks gives finer control than ChatInterface**: managing history as a list of dicts and streaming into it required `queue()` and chained `.then()` handlers — more code, but full control over state transitions.
- **Language-specific grounding helps**: the examples teach actual Indonesian morphology (suffix attachment, `me-` prefixes, aspect markers), so the model's explanations are grammatically correct rather than generic.

## Run it

```bash
python -m language_buddy.app
# → http://127.0.0.1:7860
```

Open the URL, and start with the suggested opener: *"Halo Pak Budi! Saya baru belajar Bahasa Indonesia."*
