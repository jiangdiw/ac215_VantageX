"""Everything you may want to tune lives here: scope, filters, cadence."""

import re

# --- scope -------------------------------------------------------------------------------------
ARXIV_CATEGORIES = ["cs.CL", "cs.LG", "cs.AI"]

GITHUB_TOPICS = [
    "llm", "large-language-models", "generative-ai", "machine-learning", "deep-learning",
    "artificial-intelligence", "ai-agents", "rag", "retrieval-augmented-generation", "mcp",
    "model-context-protocol", "diffusion-models", "reinforcement-learning", "transformers",
    "nlp", "pytorch",
]
GITHUB_MIN_STARS = 2          # ignore repos below this at observation time (keeps volume sane)

HN_MIN_POINTS = 10            # Hacker News stories below this are ignored

HF_KINDS = ["models", "datasets", "spaces"]
HF_NOTABLE_MIN_LIKES = 3      # backfill keeps an item if likes >= this ...
HF_NOTABLE_MIN_DOWNLOADS = 300  # ... or downloads >= this
HF_DAILY_NEW_CAP = 5000       # max newly created items kept per kind per daily run

BSKY_QUERIES = [
    "LLM", "large language model", "GPT", "Claude", "Gemini", "Llama", "DeepSeek", "Qwen",
    "AI agent", "agentic", "RAG", "fine-tuning", "diffusion model", "reinforcement learning",
    "MCP", "open weights", "AI research",
]
BSKY_CAP_PER_WINDOW = 300     # max posts kept per (query, day)

# --- cadence -----------------------------------------------------------------------------------
# A daily run looks back this many days so late-arriving items and changing metrics are refreshed.
DAILY_LOOKBACK_DAYS = {"arxiv": 3, "hackernews": 7, "github": 30, "huggingface": 3, "bluesky": 2}

# `check` reports a source as stale when its last successful daily run is older than this.
STALE_HOURS = {"arxiv": 36, "hackernews": 36, "github": 36, "huggingface": 36, "bluesky": 36}
FREEZE_MAX_AGE_DAYS = 8
# The freeze processes a big source in this many hash buckets so it never holds it all in memory.
FREEZE_SHARDS = {"bluesky": 8}

# --- cleaning applied when a data version is frozen (raw files are never changed) -----------------
CLEAN_VERSION = "clean.v1"
LANGUAGE_FILTER_SOURCES = ["bluesky", "github"]   # arXiv, Hacker News and Hugging Face are English already
KEEP_UNKNOWN_LANGUAGE = True                      # very short / link-only text: keep unless it is declared non-English
# Search terms that often match something else. A post found only through such a term is kept only if its text
# also contains one of the context words (e.g. "llama" must come with "model", "meta", "ollama", ...).
AMBIGUOUS_TERMS = {
    "Llama": r"\bllama\s?-?\d|llama\.cpp|ollama|\bmeta\b|\bllms?\b|\bmodels?\b|weights|fine-?tun|open[- ]source|\bai\b|gguf|ggml|inference|quantiz|hugging ?face|mistral|qwen|deepseek|\bgpt",
    "RAG": r"retriev|vector|embedding|\bllms?\b|chunk|langchain|llamaindex|knowledge base|\bagents?\b|\bai\b|rerank|generation|pipeline|prompt",
    "MCP": r"model context protocol|\bserver|\bclient|\btools?\b|\bagents?\b|claude|\bllms?\b|\bai\b|anthropic|cursor|\bapi\b|oauth|protocol",
    "Gemini": r"google|\bai\b|\bmodels?\b|\bllms?\b|chatgpt|\bgpt|claude|deepmind|openai|anthropic|gemini\s?\d|gemini (pro|flash|ultra|nano|advanced)|\bapi\b|prompt|bard",
    "Claude": r"anthropic|\bai\b|\bllms?\b|\bmodels?\b|opus|sonnet|haiku|claude code|prompt|chatbot|chatgpt|\bgpt|cowork|\bagents?\b|\bmcp\b|\bapi\b|skills",
    "GPT": r"chatgpt|openai|\bmodels?\b|\bllms?\b|prompt|gpt-?\d|\bai\b|\bagents?\b|fine-?tun|chatbot|\btokens?\b|codex",
}

# --- politeness --------------------------------------------------------------------------------
MIN_INTERVAL_SECONDS = {
    "arxiv": 4.0,          # arXiv asks for at most one request every 3 seconds; keep a margin
    "hackernews": 0.3,
    "github_token": 2.2,   # search API: 30 requests per minute with a token
    "github_anon": 6.5,    # 10 per minute without
    "huggingface": 0.5,
    "bluesky": 0.4,
}

# --- "is this about AI?" filter, used for Hacker News (arXiv/GitHub/HF are scoped by category/topic)
AI_TERMS = [
    r"\bai\b", r"\bllms?\b", r"\bgpt[-\s]?\d*", r"chatgpt", r"openai", r"anthropic", r"\bclaude\b",
    r"\bgemini\b", r"\bllama\s?\d*", r"\bmistral\b", r"deepseek", r"\bqwen", r"\bgrok\b",
    r"\btransformers?\b", r"neural", r"deep learning", r"machine learning", r"\bml\b",
    r"diffusion", r"\brag\b", r"\bagentic\b", r"\bmcp\b", r"fine-?tun", r"reinforcement learning",
    r"language models?", r"\bnlp\b", r"pytorch", r"tensorflow", r"hugging ?face", r"embeddings?",
    r"copilot", r"\bsora\b", r"stable diffusion", r"\bchatbots?\b",
]
AI_PATTERN = re.compile("|".join(AI_TERMS), re.IGNORECASE)
