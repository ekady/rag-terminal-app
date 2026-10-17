# Job Description Analyzer

A Gradio app that turns a **job-posting URL** into a structured, actionable analysis: required skills, a cover-letter hook, and interview-prep questions — streamed token-by-token as you watch.

## Purpose

Combine two LLM skills in one small product:

1. **Web scraping** — fetch a live careers page and extract only the visible, meaningful text.
2. **Structured extraction via prompting** — force the LLM to output a predictable markdown format (skills list, cover-letter opening, interview questions) instead of free-form chatter.

It also demonstrates a clean **three-class architecture** (scraper → provider → analyzer) that keeps each concern swappable.

## Files

| File | Role |
|------|------|
| `app.py` | Gradio `Blocks` UI — URL input, Analyze button, streaming markdown output |
| `website.py` | `Website` class: fetch HTML, strip boilerplate, return clean text |
| `provider.py` | `Provider` class: thin streaming wrapper around the OpenAI chat API |
| `analyzer.py` | `Analyzer` class: system prompt + orchestration of scrape → prompt → stream |

## Theory

### Pipeline decomposition

```
URL ──▶ Website.extract_text ──▶ Analyzer.analyze ──▶ Provider.stream_response ──▶ UI
         (scrape + clean)         (system prompt)         (OpenAI streaming)
```

Each class has one job. `Website` knows about HTTP and BeautifulSoup but nothing about LLMs. `Provider` knows about OpenAI but nothing about job postings. `Analyzer` holds the domain prompt and wires the two together. Swapping OpenAI for Anthropic means editing only `Provider`; swapping the scrape target means editing only `Website`.

### Boilerplate removal is half the value

`website.py` doesn't just `get_text()` — it deliberately destroys the parts of the page that aren't content:

- Removes `<script>`, `<style>`, `<meta>`, `<link>` tags outright.
- Walks every remaining element and deletes anything whose `class` or `id` contains nav/footer/sidebar/cookie/ad/modal keywords.

This matters because careers pages are ~80% chrome. Feeding raw HTML text to the LLM wastes tokens on "Cookie Settings · Accept All" and dilutes the model's attention. Clean input → sharper analysis.

### Structured output through prompt design

The system prompt in `analyzer.py` doesn't just say "analyze this job." It specifies:

- **Exactly three sections** (skills / cover letter / interview questions).
- **Exact markdown headers** for each.
- **Length budgets** (2–3 sentences, 5–8 bullets, 3 questions).

No fine-tuning, no JSON mode — just a prompt that pins the output shape. The Gradio UI renders it as markdown for free.

### Streaming with generators

`Provider.stream_response` is a generator yielding one token at a time (`stream=True`). `app.py` consumes it and `yield`s a growing string into the markdown component — so the user reads the analysis as it's written, which feels far faster than waiting for the full response on slow models.

## What was learned

- **Scraping is a first-class part of the LLM app**: the quality of the analysis is bounded by the quality of the extracted text. Time spent on boilerplate removal pays for itself.
- **Class-based decomposition beats one big script**: `Website` / `Provider` / `Analyzer` are independently testable and independently replaceable. The notebook in `notebooks/` was the prototype for this — productionizing it meant splitting responsibilities, not rewriting logic.
- **Prompt length is a design surface**: the system prompt here is long and prescriptive on purpose. For extraction tasks, specificity in the prompt is cheaper than post-processing the output.
- **User-Agent headers are not optional**: `website.py` sets a browser-like UA because many careers sites (including the example GitHub URL) reject default `python-requests` clients.
- **Gradio `Blocks` > `ChatInterface` for non-chat flows**: this is a one-shot input→output tool, not a conversation, so `Blocks` with a button and a markdown panel is the right primitive.

## Run it

```bash
python -m job-desc-analyzer.app
# → http://127.0.0.1:7860
```

Paste a job-posting URL (the app suggests a GitHub careers link as a demo) and hit **Analyze**.
