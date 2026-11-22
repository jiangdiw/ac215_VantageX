"""Find "name-like" terms in text and merge spelling variants.

New things usually arrive with a name (o1, DeepSeek-R1, GRPO, MCP, Qwen3-8B). The trend exploration
(experiments/trend_exploration, section 2.4) found names to be a better unit than clustered topics, and spelling
variants (llama3 / llama-3 / Llama-3-8B-Instruct) to be the largest source of errors. So every name is reduced to
a canonical key; the most common original spelling is kept for display.
"""
from __future__ import annotations

import re

# A token: letters/digits with inner '-' or '.', e.g. "DeepSeek-R1", "qwen2.5", "GPT-4o".
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-\.]*[A-Za-z0-9]")
_URL = re.compile(r"https?://\S+|www\.\S+|\b[\w\-]+\.(?:com|org|net|io|ai|app|dev|co|xyz)(?:/\S*)?", re.IGNORECASE)
_MENTION = re.compile(r"(?<![\w])@[\w.\-]+")

# Upper-case words that are vocabulary, not names of new things.
_COMMON_CAPS = {
    "AI", "AGI", "ASI", "LLM", "NLP", "ML", "DL", "RL", "CV", "NN", "GPU", "CPU", "TPU", "NPU", "API", "SDK", "CLI",
    "IDE", "OSS", "SOTA", "US", "UK", "EU", "USA", "NYC", "SF", "LA", "HN", "PDF", "CEO", "CTO", "IT", "OK", "TV",
    "PC", "AM", "PM", "URL", "HTTP", "HTTPS", "JSON", "SQL", "CSS", "HTML", "XML", "YAML", "IOS", "AWS", "GCP", "MIT",
    "PHD", "FAQ", "DIY", "RT", "QA", "UI", "UX", "OS", "IO", "ID", "VR", "AR", "XR", "IOT", "MVP", "ROI", "KPI",
    "SAAS", "DM", "PR", "DOI", "TLDR", "FYI", "IMO", "IMHO", "LOL", "OMG", "BTW", "ASAP", "NEW", "THE", "AND", "FOR",
    "NOT", "YOU", "ALL", "ARE", "BUT", "CAN", "HOW", "WHY", "WHAT", "THIS", "THAT", "WITH", "FROM", "JUST", "NOW",
    "GOP", "FBI", "CIA", "NSA", "DOJ", "DOD", "NASA", "UN", "WHO", "NHS", "BBC", "CNN", "NYT", "WSJ", "LGBTQ",
    # generic engineering / statistics acronyms
    "DNS", "VPS", "VPN", "SMS", "SSH", "TCP", "UDP", "IP", "CDN", "AST", "EMA", "FFT", "EDA", "KL", "IOU", "MSE",
    "MAE", "RMSE", "AUC", "ROC", "SVM", "PCA", "CNN", "RNN", "GAN", "VAE", "MLP", "GDPR", "NIST", "IPO", "AMD",
    "YC", "SSD", "RAM", "USB", "LED", "CSV", "PNG", "JPG", "SVG", "GIF", "MP4", "RSS", "SEO", "CRM", "ERP", "STDIO",
    "OCR", "TTS", "ASR", "STT", "NER", "POS", "KV", "CO2",
}
# Hyphenated words like "AI-powered" or "LLM-based" are descriptions, not names.
_GENERIC_TAILS = {
    "based", "powered", "driven", "generated", "assisted", "augmented", "native", "first", "aware", "free", "style",
    "like", "level", "scale", "specific", "related", "enabled", "friendly", "centric", "guided", "oriented",
    "agnostic", "ready", "only", "wise", "focused", "heavy", "proof", "made", "written", "created", "led", "induced",
}
# Canonical keys that look like names but are units, dates, versions or hardware-agnostic jargon.
_NOT_A_NAME = re.compile(
    r"^(?:\d+(?:\.\d+)*(?:st|nd|rd|th|s|k|m|b|x|d|p|gb|mb|kb|tb|ms|fps|hz|ghz|mhz|px|bit|bits|am|pm|h|min|yo|yr|yrs)"
    r"|v\d+(?:\.\d+)*|q[1-4]|h[12]|\d{4}\.\d{4,5}(?:v\d+)?|\d+(?:\.\d+)+|[a-z]|.*\.(?:py|js|ts|md|json|txt|pdf|png|jpg)"
    r"|(?:[a-z]\.)+[a-z]?"            # U.S, A.I.
    r"|[wsfx]\d{2}|p\d{2}"            # Y Combinator batches: W26, S26, F25, X25, P26
    r"|\d+[a-z]?-[a-z]+(?:-[a-z]+)*"  # 5-fold, 3d-modeling, 4k-context
    r")$"
)
# Size and packaging suffixes that do not change which thing is meant: Llama-3-8B-Instruct-GGUF -> llama3.
_SUFFIX = re.compile(
    r"(?:[-_.](?:\d+(?:\.\d+)?[bmk]|a\d+(?:\.\d+)?b|\d+x\d+(?:\.\d+)?b|instruct|chat|base|it|hf|gguf|ggml|awq|gptq|"
    r"exl2|mlx|onnx|fp8|fp16|bf16|int4|int8|4bit|8bit|q\d(?:_k)?(?:_[msl])?|preview|latest|distill|"
    # size / speed tiers of one model family: Gemini-3-Pro, GLM-4.7-Flash, o4-mini -> gemini3, glm4.7, o4
    r"pro|flash|mini|turbo|lite|nano|max|plus|ultra|small|medium|large|xl|tiny|next))+$"
)
# A model-size token inside an id ("-27B", "_1.5b"): the family is what comes before it.
_SIZE = re.compile(r"[-_]\d+(?:\.\d+)?[bm](?=[-_.]|$)", re.IGNORECASE)


def _parts_are_plain_words(token: str) -> bool:
    """True for title-cased compounds like "Self-Distillation" or "On-Policy": no part has an inner capital,
    a digit or is an acronym, so the capital letters only come from title case."""
    for part in token.split("-"):
        if any(c.isdigit() for c in part) or sum(c.isupper() for c in part) >= 2 or re.search(r"[a-z][A-Z]", part):
            return False
    return True


def _is_name_like(token: str) -> bool:
    has_digit = any(c.isdigit() for c in token)
    has_alpha = any(c.isalpha() for c in token)
    if not has_alpha:
        return False
    upper = token.upper()
    common = upper in _COMMON_CAPS or (upper.endswith("S") and upper[:-1] in _COMMON_CAPS)
    # two capitals inside one hyphen part (GRPO, MoE-LLaVA), not one capital per title-cased word (Self-Play)
    acronym = any(sum(c.isupper() for c in part) >= 2 for part in token.split("-")) and not common
    camel = re.search(r"[a-z][A-Z]", token) is not None
    hyphen_name = "-" in token and any(c.isupper() for c in token) and not _parts_are_plain_words(token)
    if "-" in token and not has_digit:
        parts = token.split("-")
        if parts[-1].lower() in _GENERIC_TAILS:
            return False
        first = parts[0].upper()
        if len(parts) == 2 and (first in _COMMON_CAPS or first.rstrip("S") in _COMMON_CAPS):
            return False            # "LLM-maintained", "AI-native": a description, not a name
    if common and not has_digit:
        return False
    return (has_digit and has_alpha) or acronym or camel or hyphen_name


def canonical(token: str) -> str | None:
    """Merge spelling variants into one key; None when the result is not a usable name."""
    key = token.lower().strip(".-")
    if "/" in key:                     # org/model or owner/repo -> model or repo
        key = key.rsplit("/", 1)[-1]
    previous = None
    while previous != key:             # strip stacked suffixes: -8b-instruct-gguf
        previous = key
        key = _SUFFIX.sub("", key)
    key = re.sub(r"(?<=[a-z])[-_](?=\d)", "", key)   # llama-3 -> llama3, gpt-4o -> gpt4o, qwen-2.5 -> qwen2.5
    key = re.sub(r"(?<=\d)[-_](?=\d)", ".", key)     # gpt5-6 -> gpt5.6 (same as GPT-5.6)
    key = key.strip(".-_")
    if len(key) < 2 or _NOT_A_NAME.match(key):
        return None
    if not any(c.isalpha() for c in key):
        return None
    return key


def clean_text(text: str) -> str:
    """Remove links and @mentions so that URLs and handles do not produce names."""
    return _MENTION.sub(" ", _URL.sub(" ", text or ""))


def extract(text: str) -> dict[str, str]:
    """-> {canonical key: one original spelling} for the name-like tokens in `text`."""
    out: dict[str, str] = {}
    for raw in _TOKEN.findall(clean_text(text)):
        token = raw.rstrip(".")
        if not _is_name_like(token):
            continue
        key = canonical(token)
        if key is not None and key not in out:
            out[key] = token
    return out


def extract_id(identifier: str, whole: bool = False) -> dict[str, str]:
    """Names in a GitHub "owner/repo" or Hugging Face "org/model" id: only the part after the slash counts.

    whole=True also keeps the full id as one name. Model ids are names even when they are lower-case without
    digits ("smollm"), and fine-tunes of one base model share its canonical key after suffix stripping.
    """
    tail = identifier.rsplit("/", 1)[-1]
    out = extract(tail.replace("_", "-"))
    if whole:
        # Model family: the part before a size token, e.g. "Qwen3.8-27B-TURBO-Uncensored" -> qwen3.8
        size = _SIZE.search(tail)
        if size and size.start() > 0:
            family = canonical(tail[: size.start()])
            if family is not None and len(family) >= 3:
                out.setdefault(family, tail[: size.start()])
        # The whole id, when it looks like a model name (has a digit or an inner capital): "SmolLM", "LTX-Video"
        key = canonical(tail)
        if key is not None and len(key) >= 3 and (any(c.isdigit() for c in tail) or re.search(r"[a-z][A-Z]", tail)
                                                  or sum(c.isupper() for c in tail) >= 2):
            out.setdefault(key, tail)
    return out
