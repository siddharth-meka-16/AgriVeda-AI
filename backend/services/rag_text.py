"""Multilingual text normalization, HTML extraction, section chunking, and crop aliases."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser

_STOPWORDS = frozenset(
    {
        "the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "is", "are",
        "was", "were", "with", "by", "from", "at", "as", "that", "this", "it",
        "be", "can", "how", "what", "when", "where", "which", "why", "do", "does",
        "should", "i", "my", "our", "you", "your", "crop", "crops", "plant", "plants",
    }
)

# Covered priority crops + English / Telugu / Hindi / romanized aliases
CROP_ALIASES: dict[str, tuple[str, ...]] = {
    "tomato": (
        "tomato", "tomatoes", "tamata", "tamatar", "టమోటా", "టమాటా", "టమాటో", "टमाटर",
    ),
    "paddy": (
        "paddy", "rice", "vari", "dhaan", "dhan", "chawal", "వరి", "బియ్యం", "धान", "चावल",
    ),
    "chilli": (
        "chilli", "chillies", "chili", "pepper", "mirchi", "mirapa", "మిరప", "మిర్చి", "मिर्च", "लाल मिर्च",
    ),
    "cotton": (
        "cotton", "kapas", "patthi", "patti", "పత్తి", "కపాస్", "कपास", "रुई",
    ),
    "maize": (
        "maize", "corn", "makka", "mokkajonna", "మొక్కజొన్న", "मक्का", "भुट्टा",
    ),
    "groundnut": (
        "groundnut", "peanut", "peanuts", "moongfali", "verusenaga", "వేరుశనగ", "మూంగ్‌ఫలి", "मूंगफली",
    ),
}

# Explicit uncovered crops so queries for these do not falsely match covered crops
UNCOVERED_CROP_ALIASES: dict[str, tuple[str, ...]] = {
    "strawberry": ("strawberry", "strawberries", "స్ట్రాబెర్రీ", "स्ट्रॉबेरी"),
    "tea": ("tea", "చాయ్", "తేయాకు", "चाय"),
    "apple": ("apple", "apples", "ఆపిల్", "सेब"),
    "saffron": ("saffron", "kesar", "కుంకుమపువ్వు", "केसर"),
    "coffee": ("coffee", "కాఫీ", "कॉफ़ी"),
    "grape": ("grape", "grapes", "ద్రాక్ష", "अंगूर"),
    "banana": ("banana", "అరటి", "केला"),
    "mango": ("mango", "మామిడి", "आम"),
    "sugarcane": ("sugarcane", "చెరకు", "गन्ना"),
    "wheat": ("wheat", "గోధుమ", "गेहूं", "गेहूँ"),
}

# Multilingual agricultural topic & symptom terms mapped to canonical English BM25 expansion terms
TOPIC_ALIASES: dict[str, tuple[str, ...]] = {
    "blight leaf spot disease fungal": (
        "blight", "spot", "spots", "yellowing", "rot", "wilt", "mosaic", "curl",
        "disease", "fungus", "ఆకు మచ్చ", "మచ్చలు", "తెగులు", "వడలి", "ఎండు", "झुलसा", "धब्बे", "रोग", "पत्ती", "मुरझाना",
    ),
    "pest insect borer whitefly thrips aphid management": (
        "pest", "insect", "borer", "whitefly", "thrips", "aphid", "bollworm", "mite", "trap",
        "పురుగు", "దోమ", "తెల్లదోమ", "తామర", "కాయతొలుచు", "कीट", "इल्ली", "सफेद मक्खी", "थ्रिप्स",
    ),
    "irrigation water scheduling drip critical stage drainage": (
        "irrigation", "water", "watering", "drip", "moisture", "drainage", "drought",
        "నీరు", "నీటిపారుదల", "తడి", "డ్రిప్", "తేమ", "सिंचाई", "पानी", "नमी", "ड्रिप",
    ),
    "fertilizer nutrient nitrogen phosphorus potassium urea soil": (
        "fertilizer", "fertiliser", "nutrient", "nutrients", "urea", "npk", "manure", "compost", "potash", "zinc",
        "ఎరువు", "ఎరువులు", "పోషకాలు", "నత్రజని", "భాస్వరం", "పొటాష్", "खाद", "उर्वरक", "पोषक", "यूरिया", "मिट्टी",
    ),
    "variety sowing nursery transplant spacing seed crop": (
        "variety", "varieties", "seed", "sowing", "nursery", "spacing", "transplant", "harvest",
        "విత్తనం", "విత్తనాలు", "నారు", "రకం", "కోత", "బీజ్", "बीज", "नर्सरी", "बुवाई", "किस्म",
    ),
}

REGION_ALIASES: dict[str, tuple[str, ...]] = {
    "Tamil Nadu": ("tamil nadu", "tnau", "coimbatore", "madurai", "trichy"),
    "Andhra Pradesh": ("andhra pradesh", "andhra", "vijayawada", "guntur", "krishna", "angrau", "rayalaseema"),
    "Telangana": ("telangana", "hyderabad", "warangal", "karimnagar"),
    "All India": ("india", "icar", "ppqs", "national", "kharif", "rabi"),
}

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[\u0900-\u097F]+|[\u0C00-\u0C7F]+")


def normalize_unicode(text: str) -> str:
    """Apply Unicode NFC normalization and collapse noisy whitespace."""
    normalized = unicodedata.normalize("NFC", text or "")
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    # Rejoin hyphenated line breaks typical in PDFs (e.g. "irrig-\nation")
    normalized = re.sub(r"([A-Za-z])-\n([A-Za-z])", r"\1\2", normalized)
    normalized = re.sub(r"[ \t\f\v]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def estimate_token_count(text: str) -> int:
    """Lightweight token estimator compatible with multi-script text (zero model deps)."""
    if not text:
        return 0
    tokens = _TOKEN_RE.findall(text)
    total = 0
    for tok in tokens:
        if ord(tok[0]) >= 0x0900:
            # Indic script tokens frequently split into 2-3 subword pieces.
            total += max(1, (len(tok) + 2) // 3)
        else:
            total += 1
    return total


def tokenize_for_bm25(text: str) -> list[str]:
    """Unicode-aware tokenizer for English, Telugu, and Hindi BM25 retrieval."""
    cleaned = normalize_unicode(text)
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(cleaned):
        if raw.isascii():
            low = raw.lower()
            if len(low) <= 1 or low in _STOPWORDS:
                continue
            tokens.append(low)
        else:
            tokens.append(raw)
    return tokens


@dataclass(frozen=True)
class QueryAnalysis:
    """Normalized query with detected crops, region, topic expansions, and language."""

    original_query: str
    normalized_query: str
    detected_language: str
    detected_crops: tuple[str, ...]
    detected_uncovered_crops: tuple[str, ...]
    detected_region: str | None
    bm25_tokens: tuple[str, ...]
    dense_query_text: str


def detect_script_language(text: str) -> str:
    """Detect whether query primarily contains Telugu, Hindi (Devanagari), or English."""
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "te"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    return "en"


def analyze_query(raw_query: str) -> QueryAnalysis:
    """Normalize multilingual query and extract crop/region/topic hints without alteration."""
    normalized = normalize_unicode(raw_query)
    lowered = normalized.lower()
    lang = detect_script_language(normalized)

    detected_crops: list[str] = []
    for crop, aliases in CROP_ALIASES.items():
        if any(alias in lowered or alias in normalized for alias in aliases):
            detected_crops.append(crop)

    detected_uncovered: list[str] = []
    for crop, aliases in UNCOVERED_CROP_ALIASES.items():
        if any(alias in lowered or alias in normalized for alias in aliases):
            detected_uncovered.append(crop)

    detected_region: str | None = None
    for region, aliases in REGION_ALIASES.items():
        if any(alias in lowered for alias in aliases):
            detected_region = region
            break

    base_tokens = tokenize_for_bm25(normalized)
    expanded_terms: list[str] = list(base_tokens)
    for crop in detected_crops:
        expanded_terms.append(crop)
        if crop == "paddy":
            expanded_terms.append("rice")
    for eng_expansion, aliases in TOPIC_ALIASES.items():
        if any(alias in lowered or alias in normalized for alias in aliases):
            expanded_terms.extend(eng_expansion.split())

    dense_query = normalized
    if lang in ("te", "hi") and (detected_crops or len(expanded_terms) > len(base_tokens)):
        hint_words = " ".join(dict.fromkeys(expanded_terms[len(base_tokens) :]))
        if hint_words:
            dense_query = f"{normalized} ({hint_words})"

    return QueryAnalysis(
        original_query=raw_query,
        normalized_query=normalized,
        detected_language=lang,
        detected_crops=tuple(dict.fromkeys(detected_crops)),
        detected_uncovered_crops=tuple(dict.fromkeys(detected_uncovered)),
        detected_region=detected_region,
        bm25_tokens=tuple(expanded_terms),
        dense_query_text=dense_query,
    )


class _TextHTMLParser(HTMLParser):
    """Lightweight stdlib HTML text extractor skipping navigation/scripts/styles."""

    _SKIP_TAGS = frozenset({"script", "style", "noscript", "nav", "header", "footer"})
    _BLOCK_TAGS = frozenset(
        {"h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "li", "tr", "td", "th", "br"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and t in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and t in {"h1", "h2", "h3", "h4", "p", "tr", "li"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        return normalize_unicode(" ".join(self._parts))


def clean_html_to_text(html_text: str) -> str:
    """Extract clean readable agricultural text from HTML without extra deps."""
    parser = _TextHTMLParser()
    parser.feed(html_text)
    parser.close()
    lines = [line.strip() for line in parser.get_text().splitlines() if line.strip()]
    return normalize_unicode("\n".join(lines))


@dataclass(frozen=True)
class RawSection:
    """Logical section/page extracted from an official PDF or HTML guide."""

    text: str
    page_number: int | None = None
    section_heading: str = ""


@dataclass(frozen=True)
class DocumentChunk:
    """Validated, deduplicated section-aware chunk ready for BM25 and ChromaDB."""

    chunk_id: str
    source_id: str
    text: str
    token_count: int
    page_number: int | None
    section_heading: str
    content_hash: str


def build_chunk_id(
    source_id: str,
    page_number: int | None,
    chunk_index: int,
    content_hash: str,
) -> str:
    """Generate stable deterministic chunk ID."""
    page_tag = f"p{page_number}" if page_number is not None else "p0"
    return f"{source_id}_{page_tag}_c{chunk_index}_{content_hash[:8]}"


def _split_long_paragraph(para: str, max_tokens: int) -> list[str]:
    sentences = re.split(r"(?<=[.!?।])\s+", para)
    segments: list[str] = []
    cur: list[str] = []
    cur_tokens = 0
    for sent in sentences:
        sent_tokens = estimate_token_count(sent)
        if sent_tokens > max_tokens:
            words = sent.split()
            for i in range(0, len(words), max(1, max_tokens)):
                segments.append(" ".join(words[i : i + max_tokens]))
            continue
        if cur and cur_tokens + sent_tokens > max_tokens:
            segments.append(" ".join(cur))
            cur = [sent]
            cur_tokens = sent_tokens
        else:
            cur.append(sent)
            cur_tokens += sent_tokens
    if cur:
        segments.append(" ".join(cur))
    return [s.strip() for s in segments if s.strip()]


def chunk_sections(
    source_id: str,
    sections: list[RawSection],
    target_tokens: int = 400,
    overlap_tokens: int = 60,
    max_model_tokens: int = 8192,
) -> list[DocumentChunk]:
    """Chunk cleaned sections into ~400-token passages with 60-token overlap & dedup."""
    effective_target = min(target_tokens, max(100, max_model_tokens - 128))
    seen_hashes: set[str] = set()
    chunks: list[DocumentChunk] = []
    chunk_index = 0

    for sec in sections:
        cleaned = normalize_unicode(sec.text)
        if estimate_token_count(cleaned) < 20:
            continue

        paragraphs = [p.strip() for p in re.split(r"\n+", cleaned) if p.strip()]
        units: list[str] = []
        for p in paragraphs:
            if estimate_token_count(p) > effective_target:
                units.extend(_split_long_paragraph(p, effective_target))
            else:
                units.append(p)

        buffer: list[str] = []
        buffer_tokens = 0

        def _flush() -> None:
            nonlocal chunk_index
            if not buffer:
                return
            joined = normalize_unicode("\n".join(buffer))
            tok_count = estimate_token_count(joined)
            if tok_count < 15:
                return
            content_hash = hashlib.sha256(joined.encode("utf-8")).hexdigest()
            if content_hash in seen_hashes:
                return
            seen_hashes.add(content_hash)
            chunks.append(
                DocumentChunk(
                    chunk_id=build_chunk_id(source_id, sec.page_number, chunk_index, content_hash),
                    source_id=source_id,
                    text=joined,
                    token_count=tok_count,
                    page_number=sec.page_number,
                    section_heading=sec.section_heading,
                    content_hash=content_hash,
                )
            )
            chunk_index += 1

        for unit in units:
            unit_toks = estimate_token_count(unit)
            if buffer and buffer_tokens + unit_toks > effective_target:
                _flush()
                # Carry trailing ~overlap_tokens words into the next chunk window
                overlap_words = " ".join(buffer).split()
                if overlap_tokens > 0 and overlap_words:
                    tail = " ".join(overlap_words[-overlap_tokens:])
                    buffer = [tail, unit]
                    buffer_tokens = estimate_token_count(tail) + unit_toks
                else:
                    buffer = [unit]
                    buffer_tokens = unit_toks
            else:
                buffer.append(unit)
                buffer_tokens += unit_toks

        _flush()

    return chunks
