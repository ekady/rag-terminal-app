# notebooks/

Exploratory Jupyter notebooks — the **prototyping ground** for ideas that later became proper modules elsewhere in this repo.

## Purpose

Hold throwaway / experimental notebooks that explore a concept before productionizing it. This folder is deliberately unstructured: it's where "what if we tried…" lives.

## Contents

| Notebook | What it explores |
|----------|------------------|
| `website_summarize.ipynb` | Scraping a website and summarizing it three different ways with a **local LLM (Ollama)** via the OpenAI-compatible API |

## Theory

### Website scraping (the prototype)

`website_summarize.ipynb` contains the original `Website` class: fetch HTML with `requests`, parse with BeautifulSoup, strip `<script>`/`<style>` and boilerplate (nav/footer/sidebar/cookie/ad/modal), then return clean visible text.

This is the direct ancestor of `job-desc-analyzer/website.py`. The production version differs in small but important ways:

- Adds a browser-like `User-Agent` header (many sites block default `python-requests`).
- Makes `extract_text(url)` a plain method instead of a lazily-evaluated property.
- Handles `None`/string edge cases in class/id attributes more defensively.

The pattern holds: **notebook first, harden into a module later**.

### Persona-driven summarization

The notebook defines **three system prompts**, each a different summarizer persona, and runs the *same scraped content* through all three:

| Persona | Output shape |
|---------|--------------|
| Executive summary specialist | Headline + key facts + bottom line + recommended action — built for a 90-second reader |
| SEO content specialist | Meta-description opener + keyword distribution + takeaways — optimized for search ranking |
| ESL / non-native English | Top-3000 vocabulary, short sentences, no idioms — maximally accessible |

One input, three outputs, differentiated purely by system prompt. This is prompt-as-persona at its simplest: the model is unchanged; the *instructions* reshape the entire document.

### Local LLM via OpenAI-compatible API

```python
ollamaClient = OpenAI(base_url="http://localhost:11434/v1", api_key="")
```

Ollama exposes an OpenAI-compatible `/v1` endpoint, so the standard `openai` SDK works against it unchanged — only `base_url` and the model name (`llama3.2:1b`) differ. This is the cleanest way to swap cloud ↔ local: no new dependency, no new client class, just a different base URL. It also means all the streaming/prompt patterns in this repo are portable to local models for free.

## What was learned

- **Notebooks earn their keep as prototypes**: the scraper and the summarizer personas in this notebook both survived into production modules (`job-desc-analyzer/website.py` and the prompting style used across the repo). The notebook was the cheapest place to get them wrong first.
- **One model, many personas, zero retraining**: swapping only the system prompt produced three visibly different document styles from the same Llama model — evidence that persona design, not model choice, drives most output-style variance.
- **OpenAI-compatible endpoints are the universal adapter**: pointing the OpenAI SDK at Ollama took two lines. Any provider that speaks the chat-completions schema is a drop-in.
- **Small local models need sharper prompts**: `llama3.2:1b` is far less capable than GPT-4o-mini; the highly-structured system prompts here (explicit section-by-section rules) compensate by constraining the output space.
- **Scraping quality is the ceiling**: even with three clever prompts, a page full of nav text summarizes to nav text. The boilerplate removal in `Website` is what made the summaries worth reading.

## Run it

```bash
jupyter notebook notebooks/website_summarize.ipynb
```

Requires a running local Ollama instance (`ollama serve`) with `llama3.2:1b` pulled (`ollama pull llama3.2:1b`). Edit the target URL in the `Website("...")` cell to summarize any site.
