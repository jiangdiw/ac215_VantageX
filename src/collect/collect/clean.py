"""Cleaning rules applied at freeze time: keep English text, drop posts that matched a search term in another sense.

Standard library only. Language detection is a heuristic tuned for short social posts:
1. a clear majority of non-Latin letters decides the language (Japanese, Korean, Russian, Chinese, ...);
2. for Latin script, common function words of English vs Spanish, Portuguese, French, German and Italian are
   counted, plus accented letters that English text rarely has;
3. if that is inconclusive the text is "unknown", and the language the author declared (Bluesky `langs`) is used.
Raw files are never changed; only the frozen version leaves rows out.
"""
from __future__ import annotations

import re
from typing import Any

from . import config

_URL = re.compile(r"https?://\S+|www\.\S+")
_MENTION = re.compile(r"@[\w.]+")
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)

_STOP = {
    "en": "the and is are were to of that it for with this as be by at from or have has not you we they but will can my your our about just new how what when which their been more if so all out up its".split(),
    "es": "el la los las del que por con para una sus pero más como muy sin sobre también hay donde desde todo nos esta este es en un se lo al".split(),
    "pt": "não uma com para por mais como mas foi são tem está você isso ele ela seu sua já também muito ao aos pelo pela dos das do da os em um".split(),
    "fr": "le les des du une et est que qui dans pour pas sur au aux avec ce cette ces sont mais où plus par je il elle nous vous ils être comme très aussi tout leur".split(),
    "de": "der die das und ist nicht ein eine zu den dem mit auf für von im auch sich bei als wie aber oder wenn nur noch wird sind hat ich wir aus nach über".split(),
    "it": "il gli che è per con non sono del della dei delle nel nella come più ma anche questo questa un una di la le".split(),
}
_STOP = {lang: set(words) for lang, words in _STOP.items()}
_ACCENTED = set("ñçãõßüöäéèêàùúíóâîôûœ¿¡ąęłńśźżğış")


def _script_counts(letters: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ch in letters:
        o = ord(ch)
        if o < 0x250 or 0x1E00 <= o <= 0x1EFF:
            key = "latin"
        elif 0x3040 <= o <= 0x30FF:
            key = "ja"
        elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            key = "han"
        elif 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF:
            key = "ko"
        elif 0x0400 <= o <= 0x04FF:
            key = "ru"
        elif 0x0600 <= o <= 0x06FF:
            key = "ar"
        elif 0x0590 <= o <= 0x05FF:
            key = "he"
        elif 0x0E00 <= o <= 0x0E7F:
            key = "th"
        elif 0x0900 <= o <= 0x097F:
            key = "hi"
        elif 0x0370 <= o <= 0x03FF:
            key = "el"
        else:
            key = "other"
        counts[key] = counts.get(key, 0) + 1
    return counts


def detect_language(text: str) -> str:
    """Return "en", another language code, or "unknown" (too short or inconclusive)."""
    text = _MENTION.sub(" ", _URL.sub(" ", text or ""))
    letters = "".join(ch for ch in text if ch.isalpha())
    if len(letters) < 8:
        return "unknown"
    counts = _script_counts(letters)
    non_latin = {k: v for k, v in counts.items() if k != "latin"}
    if sum(non_latin.values()) / len(letters) >= 0.3:
        top = max(non_latin, key=non_latin.get)
        if top == "han":  # Chinese characters appear in Japanese too; kana settles it
            return "ja" if non_latin.get("ja") else "zh"
        return "ja" if non_latin.get("ja") and top == "other" else top
    tokens = [t.lower() for t in _WORD.findall(text)]
    if len(tokens) < 4:
        return "unknown"
    hits = {lang: sum(1 for t in tokens if t in words) for lang, words in _STOP.items()}
    en = hits.pop("en")
    best_lang = max(hits, key=hits.get)
    best = hits[best_lang]
    accented = sum(1 for ch in letters.lower() if ch in _ACCENTED) / len(letters)
    if en >= 2 and en >= 1.5 * best and accented < 0.03:
        return "en"
    if best >= 2 and best >= 1.5 * en:
        return best_lang
    if accented >= 0.04 and en < 2:
        return "other"
    if en >= 1 and best == 0 and accented < 0.03:
        return "en"
    return "unknown"


def language_of(row: dict[str, Any]) -> str:
    """Detected language, or the declared one when detection is inconclusive."""
    detected = detect_language(f"{row.get('title') or ''} {row.get('text') or ''}")
    if detected != "unknown":
        return detected
    declared = [str(code).split("-")[0].lower() for code in (row.get("extra") or {}).get("langs") or []]
    if declared:
        return "en" if "en" in declared else declared[0]
    return "unknown"


_AMBIGUOUS = {term.lower(): re.compile(pattern, re.IGNORECASE) for term, pattern in config.AMBIGUOUS_TERMS.items()}


def is_on_topic(row: dict[str, Any]) -> bool:
    """False when every search term that found the row is ambiguous and none of its context words is present."""
    queries = row.get("queries") or ([row["query"]] if row.get("query") else [])
    if not queries:
        return True
    text = f"{row.get('title') or ''} {row.get('text') or ''}"
    for query in queries:
        pattern = _AMBIGUOUS.get(str(query).lower())
        if pattern is None or pattern.search(text):
            return True
    return False


def judge(row: dict[str, Any]) -> tuple[str, str | None]:
    """-> (language label, reason to leave the row out or None)."""
    lang = None
    if row["source"] in config.LANGUAGE_FILTER_SOURCES:
        lang = language_of(row)
        if lang == "unknown":
            if not config.KEEP_UNKNOWN_LANGUAGE:
                return lang, "non_english"
        elif lang != "en":
            return lang, "non_english"
    if row["source"] == "bluesky" and not is_on_topic(row):
        return lang or "unknown", "off_topic"
    return lang or "", None
