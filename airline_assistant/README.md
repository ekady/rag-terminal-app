# Airline Assistant

A terminal-based airline booking assistant that demonstrates **LLM tool calling** (also known as function calling). The LLM doesn't just talk about flights — it actually queries a PostgreSQL database, books tickets, and cancels them on the user's behalf.

## Purpose

Explore how to give an LLM "hands" — the ability to invoke real Python functions backed by a real database. Instead of answering purely from training data, the model decides *when* to call a tool, *which* tool to call, and *with what arguments*, then incorporates the tool's result into its reply.

## Files

| File | Role |
|------|------|
| `app.py` | Chat loop, OpenAI tool schemas, and the tool-call executor |
| `tools_assistant.py` | The actual tools: each function wraps one SQL operation |
| `db.py` | Connection helper, schema setup (`airline_prices`, `bookings`), seed data |

## Theory

### The tool-calling loop

The core pattern in `app.py` (`handle_tool_calls`) is a **while-loop over tool calls**:

1. Send the conversation + tool schemas to OpenAI.
2. If the response contains `tool_calls`, execute each function locally.
3. Append the result as a `role: "tool"` message, keyed by `tool_call_id`.
4. Call the model again — it now sees the tool output and can respond *or* call another tool.
5. Repeat until the model returns a plain message with no `tool_calls`.

This is what makes multi-step agents possible: one user utterance can trigger a chain like *look up price → check existing bookings → insert booking → confirm*.

### Tool schemas are contracts

Each entry in `tools_openai` is a JSON Schema describing the function's name, description, and parameters. The descriptions matter — the model reads them to decide which tool fits the request. `"required"` fields constrain what the model must supply; optional fields let it ask the user for missing info (the system prompt explicitly instructs it to do so).

### Business rules live in code, not the prompt

`book_flight` enforces a max of 3 bookings per passenger — not via prompting ("please don't book more than 3"), but in Python. This is the right place for hard constraints: prompts steer behavior, code *guarantees* it.

## What was learned

- **Tool calling is a protocol, not magic**: the model emits structured arguments; your code must parse them, dispatch correctly, and always return a tool message for every `tool_call_id` — otherwise the next API call errors.
- **Argument extraction is fiddly**: the assistant in `app.py` handles the mix of optional parameters (`passenger_name` alone, `destination` alone, or both) because tools have different signatures.
- **Guardrails belong in the tools**: validating a booking limit in SQL/Python is reliable; hoping the LLM enforces it is not.
- **Agentic loops need termination conditions**: the `while last_message.tool_calls` loop ends only when the model stops requesting tools — designing tool descriptions so the model knows when it has *enough* information is part of the work.

## Run it

```bash
# 1. Create the database (once)
createdb airline_assistant
psql airline_assistant -c "CREATE EXTENSION IF NOT EXISTS vector;"  # optional; plain SQL here
python -m airline_assistant.db

# 2. Chat
python -m airline_assistant.app
```

Type `quit` to exit. Try things like:

- *"How much is a ticket to Bali?"*
- *"Book me a flight to Jakarta under the name Adi"*
- *"Cancel my booking to Bali"*
