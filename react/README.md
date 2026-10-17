# ReAct Agent (LangGraph)

A **LangGraph state-machine agent** implementing the ReAct (Reason + Act) pattern: the LLM decides whether to answer directly or call a tool, the graph routes to the right tool node, and results feed back into the agent — with explicit **retry, fallback, and circuit-breaker** resilience patterns built in.

## Purpose

Move beyond the single-loop tool calling in `airline_assistant/` to a **graph-based agent architecture** where:

- Control flow is explicit (nodes + conditional edges), not hidden in a while-loop.
- Tool failures are handled gracefully instead of crashing the conversation.
- Retrieval quality is *scored* and used to route — low-confidence internal-doc retrieval automatically falls back to web search.

## Files

| File | Role |
|------|------|
| `langgraph_agent.py` | The complete agent: tools, state, nodes, routing, graph compilation, and a demo run |

## Theory

### The ReAct loop as a graph

```
                    ┌──────────────────────────────┐
                    ▼                              │
              [agent] ──no tool_calls──▶ END       │
                    │                              │
            tool_calls│                           │
          ┌──────────┴──────────┐                 │
          ▼                     ▼                 │
   [retriever]            [web_search]────────────┤
          │                                        │
   score ≥ 0.65?──no──▶ [web_search_fallback]──────┘
          │yes
          └──────────────▶ back to [agent]
```

- **`agent` node** (`call_model`): the LLM "reason" step — decides to answer or request a tool.
- **`retriever` node**: runs `document_retriever`, *parses the relevance score out of the result*, stores it in state.
- **`route_after_retrieval`**: conditional edge that checks `retrieval_score < RELEVANCE_THRESHOLD` (0.65). Low score → web-search fallback; high score → back to agent with the doc content.
- **`web_search` node**: the public-info tool.
- **`web_search_fallback` node**: re-runs the *original human query* against web search and annotates the answer with a note that internal docs were low-confidence.

The key structural idea: **routing is data-dependent**. The graph topology is static, but which path executes depends on runtime state (relevance scores, failure counts).

### State as the single source of truth

```python
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    retrieval_score: float   # added dynamically by the retriever node
```

`add_messages` is a LangGraph *reducer*: each node returns a delta, and the reducer appends rather than replaces. The retriever node additionally writes `retrieval_score` into state — which is precisely why `route_after_retrieval` can branch on it. State is how nodes communicate without calling each other directly.

### Resilience patterns (the real lesson)

Three distinct failure-handling strategies are layered in:

1. **Retry with backoff** — `with_retry_and_fallback` retries a failing tool up to `MAX_RETRIES` times, sleeping `1.5 * attempt` seconds between tries.
2. **Graceful degradation** — if all retries fail, the node **still returns a `ToolMessage`** containing an error string. This is critical: the LLM API requires a tool response for every `tool_call_id` it issued. Returning nothing breaks the next call; returning an error string lets the model say "I couldn't check that" and continue.
3. **Circuit breaker** — `route_after_tool_decision_with_circuit_breaker` counts prior failures in state; after 2 failures it routes straight to `END`, stopping the agent from hammering a dead tool and letting its last message stand (the user is told to treat the answer as incomplete).

### Mock tools, real architecture

`web_search` and `document_retriever` return canned results — but the graph, routing, scoring, and failure handling around them are the real system. Swapping in a live search API or the actual pgvector retriever from the root RAG pipeline touches only the tool functions; the graph stays identical.

## What was learned

- **LangGraph makes control flow explicit**: unlike the hidden while-loop in `airline_assistant/`, every branch here is a named conditional edge you can visualize, test, and reason about. That's the whole value proposition of graph-based agents.
- **Always return a ToolMessage, even on failure**: the OpenAI tool-calling protocol *requires* a response per `tool_call_id`. Graceful degradation isn't optional politeness — it's protocol compliance. This is the single most important operational lesson in the file.
- **Score-based routing turns retrieval into a first-class signal**: instead of blindly trusting the retriever, the agent checks confidence and escalates to web search when internal docs are weak. Retrieval quality becomes *routable data*, not a hidden assumption.
- **Circuit breakers prevent thrashing**: without one, a persistent tool failure can loop the agent into endless retries. Counting failures in state and cutting to END is cheap and effective.
- **TypedDict state + reducers replace ad-hoc message lists**: `Annotated[list, add_messages]` gives append semantics declaratively — no manual `messages.append(...)` across nodes.
- **The graph topology is the architecture**: swapping the mock retriever for the real pgvector search from the root pipeline would be a two-line change to `document_retriever`. Everything above it — routing, retry, fallback — is already built.

## Run it

```bash
python -m react.langgraph_agent
```

Runs a demo query (*"What is the right exercise for ITBS?"*) through the compiled graph and prints the final agent message. Requires `OPENAI_API_KEY` in `.env` and the `langgraph` / `langchain-openai` packages from `requirements.txt`.
