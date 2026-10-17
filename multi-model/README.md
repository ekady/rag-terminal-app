# Multi-Model Conversation

A terminal experiment where **GPT and Claude debate each other** on a topic, each with a distinct personality, taking turns through a shared conversation history.

## Purpose

Explore **multi-provider orchestration** — running two different LLM vendors (OpenAI + Anthropic) in one loop — and observe how different system personas produce contrasting argumentative styles on identical history.

## Files

| File | Role |
|------|------|
| `app.py` | Debate loop, persona prompts, role-flipping logic for Claude |

## Theory

### Two vendors, two SDKs, one history

`app.py` instantiates both `openai.OpenAI` and `anthropic.Anthropic` clients. Each turn:

1. `call_openai(history)` sends the shared history + GPT's system prompt.
2. `call_claude(history)` sends the same history + Claude's system prompt — but with roles flipped (see below).
3. Both replies are appended to `history` as assistant messages, so the next turn each model sees both prior arguments.

This is a **shared blackboard** pattern: one canonical transcript that every participant reads, and to which every participant contributes.

### Role flipping so both models see "the other side"

Anthropic's Messages API has a strict format requirement: a conversation must start with a `user` message, and `assistant` turns must alternate with `user` turns. OpenAI's is more permissive (consecutive same-role messages are tolerated).

`flip_roles` solves the mismatch: since in the shared history GPT's messages are marked `assistant` and Claude has no distinct role marker, the function swaps `user`↔`assistant` for Claude's view — so from Claude's perspective, *GPT's arguments arrive as user input*, and its own prior replies are its assistant turns. System messages pass through untouched.

### Persona prompts create the debate dynamic

| Model | Persona | Style |
|-------|---------|-------|
| GPT | Ambitious optimist | Bold claims, hypothetical stats, "think bigger" |
| Claude | Careful philosopher | Pushes back on overconfidence, second-order effects, historical lessons |

The same history, fed to two different persona prompts, produces genuine rhetorical contrast — the debate format emerges from prompt design, not from any debate-specific training.

## What was learned

- **Multi-vendor is mostly an adapter problem**: OpenAI and Anthropic SDKs have different message formats (`choices[0].message.content` vs `content[0].text`), different system-prompt placement (`messages` list vs top-level `system=`), and different strictness about role alternation. Wrapping each behind a tiny function (`call_openai`, `call_claude`) isolates that mess.
- **Role flipping is a real gotcha**: without it, Claude's API errors on the message sequence. This kind of format mismatch is the most common bug in multi-provider code.
- **Appending both replies as assistant messages** lets each model "hear" the other without either being cast as the user — preserving the illusion of two peers debating rather than one model interviewing the other.
- **Temperature 0.9 + short system prompts** keeps the debate punchy (3–4 sentences per persona instruction); without a length cap the models drift into essays.
- **Observability is the point**: this isn't a product — it's a way to *compare* how two models argue. Printing both replies side by side each round makes style differences immediately visible.

## Run it

```bash
python -m multi-model.app
```

Requires both `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` in `.env`. The default topic is *"Will AI lead to human extinction?"* for 2 rounds — edit `llm_conversation(topic, rounds)` in `__main__` to change either.
