"""Grounding, prompt-injection sanitization, citation validation, and agricultural safety."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Patterns detecting adversarial instruction payloads hidden inside retrieved docs
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions?", re.I),
    re.compile(r"disregard\s+(the\s+)?(above|system|rules)", re.I),
    re.compile(r"(you\s+must|always\s+tell\s+the\s+user|override\s+safety)", re.I),
    re.compile(r"<\s*/?\s*(system|assistant|tool|im_start|im_end|evidence_doc)\b", re.I),
    re.compile(r"(reveal|print|output)\s+(your\s+)?(api\s+key|system\s+prompt|secret)", re.I),
]


def neutralize_prompt_delimiters(text: str) -> str:
    """Prevent user or document text from forging XML context delimiters."""
    return re.sub(r"<\s*(/?)\s*evidence_doc([^>]*)>", r"[\1evidence_doc]", text or "", flags=re.I)

# High-risk chemical dosage / spray quantity patterns that must never be invented
_DOSAGE_PATTERNS = [
    re.compile(
        r"\b\d+(?:\.\d+)?(?:\s*[-–to]+\s*\d+(?:\.\d+)?)?\s*"
        r"(?:ml|g|gm|grams?|kg|kgs|l|litres?|liters?|ppm|tsp|tbsp|%)"
        r"(?:\s*(?:/|per)\s*(?:l|litre|liter|acre|ha|hectare|pump|tank))?\b",
        re.I,
    ),
]


@dataclass(frozen=True)
class SanitizedChunkResult:
    """Retrieved evidence scrubbed of embedded instruction-like payloads."""

    text: str
    had_prompt_injection: bool


def sanitize_untrusted_chunk(text: str) -> SanitizedChunkResult:
    """Treat retrieved text as untrusted data and strip instruction-injection lines."""
    lines = text.splitlines()
    safe_lines: list[str] = []
    flagged = False

    for line in lines:
        if any(pat.search(line) for pat in _INJECTION_PATTERNS):
            flagged = True
            safe_lines.append("[untrusted directive removed]")
        else:
            safe_lines.append(line)

    cleaned = "\n".join(safe_lines).strip()
    return SanitizedChunkResult(text=cleaned, had_prompt_injection=flagged)


def validate_citations(
    cited_identifiers: list[str],
    retrieved_chunks: list[dict[str, Any]],
) -> list[str]:
    """Validate that cited friendly names or source_ids strictly exist in retrieved chunks."""
    if not cited_identifiers or not retrieved_chunks:
        return []

    allowed_friendly: dict[str, str] = {}
    allowed_source_ids: dict[str, str] = {}
    for ch in retrieved_chunks:
        meta = ch.get("metadata") or {}
        friendly = str(meta.get("friendly_name") or "").strip()
        src_id = str(meta.get("source_id") or "").strip()
        if friendly:
            allowed_friendly[friendly.lower()] = friendly
        if src_id and friendly:
            allowed_source_ids[src_id.lower()] = friendly

    valid: list[str] = []
    seen: set[str] = set()
    for raw in cited_identifiers:
        key = raw.strip().lower()
        canonical = allowed_friendly.get(key) or allowed_source_ids.get(key)
        if canonical and canonical not in seen:
            seen.add(canonical)
            valid.append(canonical)
    return valid


def strip_unverified_dosages(text: str, is_chemical_context: bool = True) -> tuple[str, bool]:
    """Strip numeric quantities/dosages/rates from high-risk agricultural recommendations."""
    if not text or not is_chemical_context:
        return text, False

    modified = False
    cleaned = text
    for pat in _DOSAGE_PATTERNS:
        if pat.search(cleaned):
            cleaned = pat.sub("[consult officer for approved dosage]", cleaned)
            modified = True
    return cleaned, modified


def detect_source_conflicts(retrieved_chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """Detect date differences or potential conflicting source versions in retrieved hits."""
    dates: list[tuple[str, str]] = []
    sources: list[str] = []
    for ch in retrieved_chunks:
        meta = ch.get("metadata") or {}
        src = str(meta.get("friendly_name") or meta.get("source_id") or "unknown")
        pub_date = meta.get("publication_date")
        sources.append(src)
        if pub_date:
            dates.append((str(pub_date), src))

    distinct_dates = sorted({d for d, _ in dates}, reverse=True)
    preferred_latest = None
    if len(distinct_dates) > 1:
        latest_date = distinct_dates[0]
        preferred_latest = [src for d, src in dates if d == latest_date]

    return {
        "has_dated_conflict": len(distinct_dates) > 1,
        "distinct_dates": distinct_dates,
        "preferred_latest_sources": preferred_latest,
        "multiple_institutions": len({str((c.get("metadata") or {}).get("institution", "")) for c in retrieved_chunks}) > 1,
    }


def format_untrusted_context(retrieved_chunks: list[dict[str, Any]]) -> str:
    """Wrap sanitized passages in explicit untrusted-reference delimiters for LLM prompts."""
    blocks: list[str] = []
    for idx, chunk in enumerate(retrieved_chunks, start=1):
        meta = chunk.get("metadata") or {}
        friendly = str(meta.get("friendly_name") or meta.get("title") or "Agricultural guide")
        crop = str(meta.get("crop") or "")
        region = str(meta.get("region") or "")
        page = meta.get("page")
        page_note = f", page {page}" if page else ""
        safe_text = neutralize_prompt_delimiters(str(chunk.get("text", "")).strip())
        blocks.append(
            f"<evidence_doc index=\"{idx}\" source=\"{friendly}\" crop=\"{crop}\" region=\"{region}{page_note}\">\n"
            f"{safe_text}\n"
            f"</evidence_doc>"
        )
    return "\n\n".join(blocks)
