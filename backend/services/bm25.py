"""Lightweight pure-Python Okapi BM25 lexical index for AgriVeda RAG."""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from backend.services.rag_text import tokenize_for_bm25


class BM25Index:
    """In-memory Okapi BM25 retriever loaded from a prepared corpus JSON."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._records: list[dict[str, Any]] = []
        self._doc_freqs: list[Counter[str]] = []
        self._doc_lens: list[int] = []
        self._idf: dict[str, float] = {}
        self._avgdl: float = 0.0

    @property
    def document_count(self) -> int:
        return len(self._records)

    @classmethod
    def from_records(cls, records: list[dict[str, Any]], k1: float = 1.5, b: float = 0.75) -> BM25Index:
        index = cls(k1=k1, b=b)
        index.build(records)
        return index

    @classmethod
    def from_json_file(cls, path: Path, k1: float = 1.5, b: float = 0.75) -> BM25Index:
        if not path.is_file():
            return cls(k1=k1, b=b)
        data = json.loads(path.read_text(encoding="utf-8"))
        chunks = data.get("chunks") if isinstance(data, dict) else data
        if not isinstance(chunks, list):
            return cls(k1=k1, b=b)
        return cls.from_records(chunks, k1=k1, b=b)

    def build(self, records: list[dict[str, Any]]) -> None:
        self._records = list(records)
        self._doc_freqs = []
        self._doc_lens = []
        df: Counter[str] = Counter()

        for rec in self._records:
            tokens = rec.get("bm25_tokens")
            if not isinstance(tokens, list):
                text = str(rec.get("text", ""))
                meta = rec.get("metadata") or {}
                meta_text = f"{meta.get('title', '')} {meta.get('crop', '')} {meta.get('topic', '')}"
                tokens = tokenize_for_bm25(f"{meta_text} {text}")
            counts = Counter(str(t) for t in tokens)
            self._doc_freqs.append(counts)
            doc_len = sum(counts.values())
            self._doc_lens.append(doc_len)
            for term in counts.keys():
                df[term] += 1

        n_docs = len(self._records)
        self._avgdl = (sum(self._doc_lens) / n_docs) if n_docs > 0 else 0.0
        self._idf = {}
        for term, doc_freq in df.items():
            # Standard Okapi BM25 smoothed IDF
            self._idf[term] = math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))

    def search(
        self,
        query_tokens: list[str],
        top_k: int = 10,
        crop_filter: tuple[str, ...] | None = None,
        region_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        """Score and rank documents by Okapi BM25 with optional crop/region filtering."""
        if not self._records or not query_tokens or self._avgdl <= 0.0:
            return []

        unique_terms = list(dict.fromkeys(query_tokens))
        scored: list[tuple[float, int]] = []
        crops_set = set(crop_filter) if crop_filter else set()

        for idx, rec in enumerate(self._records):
            meta = rec.get("metadata") or {}
            if crops_set:
                rec_crop = str(meta.get("crop", "")).lower()
                if rec_crop not in crops_set and rec_crop != "general":
                    continue
            if region_filter and region_filter != "All India":
                rec_region = str(meta.get("region", ""))
                if rec_region not in (region_filter, "All India"):
                    continue

            tf_map = self._doc_freqs[idx]
            dl = self._doc_lens[idx]
            if dl == 0:
                continue

            score = 0.0
            for term in unique_terms:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                idf = self._idf.get(term, 0.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self._avgdl))
                score += idf * ((tf * (self.k1 + 1.0)) / denom)

            if score > 0.0:
                scored.append((score, idx))

        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, idx in scored[:top_k]:
            rec = self._records[idx]
            results.append(
                {
                    "chunk_id": str(rec["chunk_id"]),
                    "text": str(rec["text"]),
                    "metadata": dict(rec.get("metadata") or {}),
                    "score": float(score),
                }
            )
        return results
