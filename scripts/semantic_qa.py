"""Automated semantic/readability QA checks for translated academic documents."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# Common English->Vietnamese translationese calques that make papers hard to read.
DEFAULT_VI_CALQUES: list[str] = [
    "một cách đáng kể",
    "được thực hiện bởi",
    "được đề xuất bởi",
    "đóng một vai trò",
    "như đã được đề cập",
    "có khả năng để",
    "với sự trợ giúp của",
    "bằng cách sử dụng một",
    "đã được đạt được",
    "sự hội tụ nhanh của nó",
    "cho thấy rằng một",
]

PERCENT_RE = re.compile(r"\b\d+(?:[.,]\d+)?%")
DECIMAL_RE = re.compile(r"\b\d+[.,]\d+\b")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
WORD_RE = re.compile(r"\w+", re.UNICODE)


def load_text_or_blocks(path: Path) -> str:
    """Read plain text, Markdown, LaTeX, or block-mapped JSON into searchable text."""
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(raw)
        return _flatten_json_text(data)
    if path.suffix.lower() == ".tex":
        return _strip_latex_markup(raw)
    return raw


def _flatten_json_text(data: Any) -> str:
    if isinstance(data, str):
        return data
    if isinstance(data, list):
        return "\n".join(_flatten_json_text(item) for item in data)
    if isinstance(data, dict):
        # Support {"blocks": [...]} or {"p01_b01": "..."} formats cleanly.
        if "text" in data and isinstance(data["text"], str):
            return data["text"]
        if "translated" in data and isinstance(data["translated"], str):
            return data["translated"]
        return "\n".join(_flatten_json_text(v) for v in data.values())
    return ""


def _strip_latex_markup(tex: str) -> str:
    # Remove LaTeX comments (unescaped %)
    lines = [re.sub(r"(?<!\\)%.*$", "", line) for line in tex.splitlines()]
    text = "\n".join(lines)
    # Remove common block/structural commands while keeping readable text inside braces.
    text = re.sub(r"\\begin\{[^}]+\}(?:\[[^\]]*\])?", " ", text)
    text = re.sub(r"\\end\{[^}]+\}", " ", text)
    text = re.sub(r"\\includegraphics(?:\[[^\]]*\])?\{[^}]+\}", " ", text)
    text = re.sub(r"\\(?:cite|citep|citet|ref|eqref|label|url)\{[^}]*\}", " ", text)
    text = re.sub(r"\\(?:slidebadge|vspace|hspace|setlength|renewcommand)\{[^}]*\}(?:\{[^}]*\})?", " ", text)
    text = re.sub(r"\\%", "%", text)
    text = re.sub(r"\\(?:textbf|textit|emph|texttt|underline|color)\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\\[a-zA-Z]+\*?", " ", text)
    text = re.sub(r"[{}]", " ", text)
    return re.sub(r"[ \t]+", " ", text)


def _normalize_number(token: str) -> str:
    """Normalize decimal separators so 99.26% matches 99,26%."""
    return token.replace(",", ".")


def _extract_key_numbers(text: str) -> set[str]:
    nums: set[str] = set()
    for m in PERCENT_RE.findall(text):
        nums.add(_normalize_number(m))
    for m in DECIMAL_RE.findall(text):
        # Skip tiny version-like numbers if part of URLs/DOIs by keeping decimals with <= 4 fraction digits
        frac = m.replace(",", ".").split(".")[1]
        if len(frac) <= 4:
            nums.add(_normalize_number(m))
    return nums


def _contains_phrase(haystack: str, phrase: str) -> bool:
    p = phrase.strip()
    if not p:
        return True
    pattern = re.compile(rf"(?<!\w){re.escape(p)}(?!\w)", re.IGNORECASE | re.UNICODE)
    return bool(pattern.search(haystack))


def _count_phrase(haystack: str, phrase: str) -> int:
    p = phrase.strip()
    if not p:
        return 0
    pattern = re.compile(rf"(?<!\w){re.escape(p)}(?!\w)", re.IGNORECASE | re.UNICODE)
    return len(pattern.findall(haystack))


def _find_long_sentences(text: str, max_words: int) -> list[dict[str, Any]]:
    long_items: list[dict[str, Any]] = []
    for para in re.split(r"\n\s*\n", text):
        cleaned = " ".join(para.split())
        if not cleaned:
            continue
        for sent in SENTENCE_SPLIT_RE.split(cleaned):
            # Ignore table/data-heavy fragments with lots of numbers/pipes
            if sent.count("|") >= 2 or sent.count("&") >= 2:
                continue
            words = WORD_RE.findall(sent)
            if len(words) > max_words:
                long_items.append(
                    {
                        "word_count": len(words),
                        "excerpt": (sent[:160] + "...") if len(sent) > 160 else sent,
                    }
                )
    return long_items


def _check_review_log(review_log: dict[str, Any]) -> list[dict[str, Any]]:
    unresolved: list[dict[str, Any]] = []
    for issue in review_log.get("issues", []):
        sev = str(issue.get("severity", "")).lower()
        resolved = bool(issue.get("resolved", False))
        if sev in {"critical", "major"} and not resolved:
            unresolved.append(issue)
    return unresolved


def check_translation(
    source_text: str,
    target_text: str,
    glossary: dict[str, Any] | None = None,
    review_log: dict[str, Any] | None = None,
    max_sentence_words: int = 55,
    strict_calques: bool = False,
    strict_numbers: bool = False,
) -> dict[str, Any]:
    """Run automated fidelity, terminology, readability, and MQM-reflection checks."""
    # 1. Numeric preservation (percent & decimal values)
    src_nums = _extract_key_numbers(source_text)
    tgt_nums = _extract_key_numbers(target_text)
    missing_numbers = sorted(src_nums - tgt_nums)

    # 2. Glossary enforcement
    missing_keep_english: list[str] = []
    missing_canonical_terms: list[dict[str, str]] = []
    calque_list = list(DEFAULT_VI_CALQUES)

    if glossary:
        for term in glossary.get("keep_english", []):
            if _contains_phrase(source_text, term) and not _contains_phrase(target_text, term):
                missing_keep_english.append(term)

        canonical_map = glossary.get("canonical_map", {})
        if isinstance(canonical_map, dict):
            for en_term, vi_term in canonical_map.items():
                if _contains_phrase(source_text, en_term) and not _contains_phrase(target_text, vi_term):
                    missing_canonical_terms.append({"en": en_term, "expected_vi": vi_term})

        for custom_calque in glossary.get("forbidden_calques", []):
            if custom_calque not in calque_list:
                calque_list.append(custom_calque)

    calque_hits: list[dict[str, Any]] = []
    for phrase in calque_list:
        cnt = _count_phrase(target_text, phrase)
        if cnt > 0:
            calque_hits.append({"phrase": phrase, "count": cnt})

    # 3. Readability: overly long Vietnamese sentences
    long_sentences = _find_long_sentences(target_text, max_sentence_words)

    # 4. MQM reflection gate
    unresolved_mqm: list[dict[str, Any]] = []
    if review_log is not None:
        unresolved_mqm = _check_review_log(review_log)

    failures: list[str] = []
    if unresolved_mqm:
        failures.append(f"{len(unresolved_mqm)} unresolved critical/major MQM issue(s).")
    if missing_keep_english:
        failures.append(f"Missing keep_english terms: {missing_keep_english}")
    if missing_canonical_terms:
        failures.append(f"Missing canonical glossary terms: {len(missing_canonical_terms)}")
    if strict_numbers and missing_numbers:
        failures.append(f"Missing source numbers: {missing_numbers}")
    if strict_calques and calque_hits:
        failures.append(f"Detected translationese calques: {[h['phrase'] for h in calque_hits]}")

    return {
        "ok": len(failures) == 0,
        "missing_numbers": missing_numbers,
        "missing_keep_english": missing_keep_english,
        "missing_canonical_terms": missing_canonical_terms,
        "calque_hits": calque_hits,
        "long_sentences": long_sentences,
        "unresolved_mqm": unresolved_mqm,
        "failures": failures,
    }
