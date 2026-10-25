"""Prompt caching evidence demo — proves OpenAI automatic prompt caching works.

OpenAI caches prompt *prefixes* (>= 1024 tokens for gpt-4o/4o-mini) server-side.
Whether a request hits that cache is entirely determined by its prefix bytes:

    use_cache=True   → identical prefix every call → 2nd+ call is a cache HIT
    use_cache=False  → a unique nonce line is prepended → prefix never matches
                       → always a cache MISS (OpenAI has no "disable" switch,
                         so we bust the cache by changing the prefix)

Evidence is read straight from the API response:
    response.usage.prompt_tokens_details.cached_tokens

The knowledge base text lives in knowledge_base.txt next to this file.

Usage:
    python -m cache-demo.app              # full A/B evidence (cold → warm → uncached)
    python -m cache-demo.app --cached     # only the use_cache=True scenario
    python -m cache-demo.app --uncached   # only the use_cache=False scenario

Exit code 0 = theory confirmed.
"""

import argparse
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import tiktoken
from config import Config
from openai import OpenAI
from rich.console import Console
from rich.table import Table
from rich.theme import Theme

console = Console(
    theme=Theme(
        {
            "info": "cyan",
            "warning": "yellow",
            "error": "red bold",
            "success": "green",
        }
    )
)

client = OpenAI(api_key=Config.OPENAI_API_KEY)

QUESTION = (
    "Based on the handbook above: how many remote work days per week are employees "
    "allowed, and what is the approval process?"
)

# A static knowledge base, loaded from disk so it is easy to swap out. It must be
# large enough to cross the minimum cacheable prefix (1024 tokens for gpt-4o/4o-mini)
# and byte-identical between calls.
KB_PATH = Path(__file__).resolve().parent / "knowledge_base.txt"
KNOWLEDGE_BASE = KB_PATH.read_text(encoding="utf-8").strip()

# USD per 1M input tokens: (standard price, cached price)
PRICING = {
    "gpt-4o-mini": (0.15, 0.075),
    "gpt-4o": (2.50, 1.25),
    "gpt-4.1": (2.00, 0.50),
    "gpt-4.1-mini": (0.40, 0.10),
    "gpt-4.1-nano": (0.10, 0.025),
}

MIN_CACHEABLE_TOKENS = 1024  # minimum cacheable prefix for gpt-4o/4o-mini


@dataclass
class CallResult:
    step: str
    use_cache: bool
    latency_s: float
    prompt_tokens: int
    cached_tokens: int

    @property
    def cache_pct(self) -> float:
        if not self.prompt_tokens:
            return 0.0
        return 100 * self.cached_tokens / self.prompt_tokens


def build_messages(question: str, use_cache: bool) -> list[dict]:
    """use_cache=True keeps the prefix byte-identical so OpenAI can reuse it.

    use_cache=False prepends a unique nonce, which changes the very first bytes
    of the prompt, so the request can never match a cached prefix.
    """
    system_content = KNOWLEDGE_BASE
    if not use_cache:
        system_content = f"Request-Nonce: {uuid.uuid4()}\n\n{system_content}"
    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": question},
    ]


def ask(step: str, question: str, use_cache: bool) -> CallResult:
    messages = build_messages(question, use_cache=use_cache)
    start = time.perf_counter()
    response = client.chat.completions.create(
        model=Config.LLM_MODEL,
        messages=messages,
        temperature=0.0,
    )
    latency = time.perf_counter() - start

    usage = response.usage
    details = usage.prompt_tokens_details if usage else None
    return CallResult(
        step=step,
        use_cache=use_cache,
        latency_s=latency,
        prompt_tokens=usage.prompt_tokens if usage else 0,
        cached_tokens=getattr(details, "cached_tokens", 0) or 0,
    )


def estimate_tokens(text: str) -> int:
    try:
        encoding = tiktoken.encoding_for_model(Config.LLM_MODEL)
    except KeyError:
        encoding = tiktoken.get_encoding("o200k_base")
    return len(encoding.encode(text))


def input_cost(prompt_tokens: int, cached_tokens: int) -> str:
    prices = model_prices()
    if prices is None:
        return "n/a"
    standard, cached = prices
    cost = (
        (prompt_tokens - cached_tokens) * standard + cached_tokens * cached
    ) / 1_000_000
    return f"${cost:.6f}"


def show_results(results: list[CallResult]) -> None:
    table = Table(title=f"Prompt caching evidence — model: {Config.LLM_MODEL}")
    table.add_column("step", style="info", no_wrap=True)
    table.add_column("use_cache", justify="center", no_wrap=True)
    table.add_column("latency", justify="right", no_wrap=True)
    table.add_column("prompt", justify="right", no_wrap=True)
    table.add_column("cached", justify="right", style="success", no_wrap=True)
    table.add_column("hit%", justify="right", no_wrap=True)
    table.add_column("cost", justify="right", no_wrap=True)

    for r in results:
        table.add_row(
            r.step,
            str(r.use_cache),
            f"{r.latency_s * 1000:.0f}ms",
            str(r.prompt_tokens),
            str(r.cached_tokens),
            f"{r.cache_pct:.0f}%",
            input_cost(r.prompt_tokens, r.cached_tokens),
        )
    console.print(table)


def model_prices() -> tuple[float, float] | None:
    return next((v for k, v in PRICING.items() if Config.LLM_MODEL.startswith(k)), None)


def run_scenario(mode: str, question: str) -> bool:
    """Run the requested scenario(s). Returns True when the theory holds."""
    results: list[CallResult] = []
    warm = bust = bust2 = None

    if mode in ("both", "cached"):
        cold = ask("1. cached 1st", question, use_cache=True)
        warm = ask("2. cached 2nd", question, use_cache=True)
        results.extend([cold, warm])

    if mode in ("both", "uncached"):
        bust = ask("3. uncached 1st", question, use_cache=False)
        bust2 = ask("4. uncached 2nd", question, use_cache=False)
        results.extend([bust, bust2])

    show_results(results)

    ok = True
    if warm is not None:
        if warm.cached_tokens > 0:
            savings = ""
            prices = model_prices()
            if prices:
                saved = warm.cached_tokens * (prices[0] - prices[1]) / 1_000_000
                savings = f", saving ${saved:.6f} on this call"
            console.print(
                f"\n[success]✅ HIT — {warm.cached_tokens}/{warm.prompt_tokens} "
                f"prompt tokens served from cache{savings}[/success]"
            )
        else:
            ok = False
            console.print(
                "\n[error]❌ no cache hit — caches expire after 5–10 min, "
                "or the model may not support caching; retry shortly[/error]"
            )

    if bust is not None and bust2 is not None:
        if bust.cached_tokens == 0 and bust2.cached_tokens == 0:
            console.print(
                "\n[success]✅ MISS twice — the unique nonce prefix defeats "
                "prefix matching, so nothing is ever reused[/success]"
            )
        else:
            ok = False
            console.print(
                "\n[error]❌ unexpected cache hit on a nonce-prefixed prompt[/error]"
            )

    if warm is not None and bust is not None:
        console.print(
            f"\n[info]Latency: cached warm {warm.latency_s:.2f}s vs "
            f"uncached {bust.latency_s:.2f}s for the same content[/info]"
        )

    return ok


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prove OpenAI prompt caching with a controlled A/B run."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--cached",
        action="store_true",
        help="run only the caching scenario (use_cache=True)",
    )
    group.add_argument(
        "--uncached",
        action="store_true",
        help="run only the non-caching scenario (use_cache=False)",
    )
    parser.add_argument("--question", default=QUESTION, help="question to ask")
    args = parser.parse_args()

    mode = "cached" if args.cached else "uncached" if args.uncached else "both"

    kb_tokens = estimate_tokens(KNOWLEDGE_BASE)
    if kb_tokens < MIN_CACHEABLE_TOKENS:
        console.print(
            f"[warning]⚠ knowledge base is ~{kb_tokens} tokens; OpenAI only caches "
            f"prefixes ≥ {MIN_CACHEABLE_TOKENS} tokens — extend KNOWLEDGE_BASE[/warning]"
        )
        raise SystemExit(1)
    console.print(
        f"[info]Model: {Config.LLM_MODEL} · knowledge base: ~{kb_tokens} tokens "
        f"(min cacheable prefix: {MIN_CACHEABLE_TOKENS})[/info]"
    )
    console.print(
        "[info]Note: OpenAI caching is automatic; use_cache=False is simulated "
        "with a unique nonce prefix.[/info]"
    )

    confirmed = run_scenario(mode, args.question)

    console.print()
    if confirmed:
        console.print(
            "[success]🎓 Theory confirmed: identical prefix → cache hit, "
            "changed prefix → cache miss.[/success]"
        )
        raise SystemExit(0)
    console.print("[error]Theory NOT confirmed — see messages above.[/error]")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
