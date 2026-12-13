"""Hybrid multilingual agricultural RAG service (ChromaDB + BM25 + RRF)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from backend.adapters.gemini import GeminiAdapter, ProviderAdapterError
from backend.config import Settings
from backend.services.bm25 import BM25Index
from backend.services.chroma_service import ChromaService
from backend.services.grounding import detect_source_conflicts, sanitize_untrusted_chunk
from backend.services.rag_text import analyze_query

logger = logging.getLogger("agriveda.rag")


@dataclass(frozen=True)
class RAGRetrievalResult:
    """Structured retrieval outcome with explicit provenance and fallback flags."""

    passages: list[dict[str, Any]]
    retrieval_mode: str
    grounded: bool
    semantic_used: bool
    bm25_used: bool
    semantic_error: str | None = None
    had_prompt_injection: bool = False
    conflict_info: dict[str, Any] = field(default_factory=dict)
    detected_crops: tuple[str, ...] = ()
    detected_uncovered_crops: tuple[str, ...] = ()
    detected_language: str = "en"


def reciprocal_rank_fusion(
    ranked_lists: list[list[dict[str, Any]]],
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    """Fuse dense and sparse rankings via RRF: sum(1 / (k + rank))."""
    scores: dict[str, float] = {}
    items: dict[str, dict[str, Any]] = {}

    for ranked in ranked_lists:
        for rank_idx, item in enumerate(ranked, start=1):
            cid = str(item["chunk_id"])
            scores[cid] = scores.get(cid, 0.0) + (1.0 / (rrf_k + rank_idx))
            if cid not in items:
                items[cid] = dict(item)

    ordered_ids = sorted(scores.keys(), key=lambda cid: scores[cid], reverse=True)
    fused: list[dict[str, Any]] = []
    for cid in ordered_ids:
        entry = dict(items[cid])
        entry["rrf_score"] = scores[cid]
        fused.append(entry)
    return fused


class HybridRAGService:
    """Coordinates query normalization, ChromaDB semantic retrieval, BM25, and RRF."""

    def __init__(
        self,
        settings: Settings,
        chroma: ChromaService,
        bm25: BM25Index,
        gemini: GeminiAdapter | None = None,
    ) -> None:
        self.settings = settings
        self.chroma = chroma
        self.bm25 = bm25
        self.gemini = gemini

    def _build_chroma_where(
        self,
        crops: tuple[str, ...],
        region: str | None,
    ) -> dict[str, Any] | None:
        clauses: list[dict[str, Any]] = []
        if crops:
            allowed_crops = list(dict.fromkeys([*crops, "general"]))
            clauses.append({"crop": {"$in": allowed_crops}})
        if region and region != "All India":
            clauses.append({"region": {"$in": [region, "All India"]}})
        if not clauses:
            return None
        if len(clauses) == 1:
            return clauses[0]
        return {"$and": clauses}

    def _deduplicate_and_filter(
        self,
        candidates: list[dict[str, Any]],
        max_passages: int,
    ) -> tuple[list[dict[str, Any]], bool]:
        seen_texts: set[str] = set()
        kept: list[dict[str, Any]] = []
        flagged_injection = False

        for item in candidates:
            raw_text = str(item.get("text", "")).strip()
            if not raw_text:
                continue
            sig = raw_text[:180].lower()
            if sig in seen_texts:
                continue
            seen_texts.add(sig)

            sanitized = sanitize_untrusted_chunk(raw_text)
            if sanitized.had_prompt_injection:
                flagged_injection = True

            cleaned_item = dict(item)
            cleaned_item["text"] = sanitized.text
            kept.append(cleaned_item)
            if len(kept) >= max_passages:
                break

        return kept, flagged_injection

    async def retrieve(
        self,
        query: str,
        mode: str = "hybrid",
        embed_timeout: float | None = None,
    ) -> RAGRetrievalResult:
        """Retrieve relevant grounded passages (``mode`` in ``hybrid|dense|bm25``)."""
        analysis = analyze_query(query)

        # Strict coverage gate: refuse to match covered guides for explicitly uncovered crops.
        if analysis.detected_uncovered_crops and not analysis.detected_crops:
            return RAGRetrievalResult(
                passages=[],
                retrieval_mode="abstained_unsupported_crop",
                grounded=False,
                semantic_used=False,
                bm25_used=False,
                detected_crops=analysis.detected_crops,
                detected_uncovered_crops=analysis.detected_uncovered_crops,
                detected_language=analysis.detected_language,
            )

        if self.bm25.document_count == 0:
            chroma_info = await self.chroma.info()
            if chroma_info.document_count == 0:
                return RAGRetrievalResult(
                    passages=[],
                    retrieval_mode="abstained_empty_corpus",
                    grounded=False,
                    semantic_used=False,
                    bm25_used=False,
                    detected_crops=analysis.detected_crops,
                    detected_uncovered_crops=analysis.detected_uncovered_crops,
                    detected_language=analysis.detected_language,
                )

        dense_hits: list[dict[str, Any]] = []
        semantic_used = False
        semantic_error: str | None = None

        if mode in ("hybrid", "dense"):
            chroma_info = await self.chroma.info()
            if chroma_info.document_count > 0 and self.gemini is not None and self.gemini.is_configured():
                try:
                    query_vec = await self.gemini.embed_text(
                        analysis.dense_query_text,
                        task_type="RETRIEVAL_QUERY",
                        timeout=embed_timeout,
                    )
                    where_filter = self._build_chroma_where(
                        analysis.detected_crops,
                        analysis.detected_region,
                    )
                    raw_dense = await self.chroma.query_explicit_embedding(
                        query_embedding=query_vec,
                        top_k=self.settings.rag_dense_top_k,
                        where=where_filter,
                    )
                    dense_hits = [
                        h
                        for h in raw_dense
                        if float(h.get("score", 0.0)) >= self.settings.rag_min_semantic_similarity
                    ]
                    semantic_used = True
                except (ProviderAdapterError, ValueError, RuntimeError) as exc:
                    semantic_error = str(exc)
                    logger.warning("Semantic retrieval fell back to BM25: %s", semantic_error)
            else:
                semantic_error = (
                    "ChromaDB collection empty"
                    if chroma_info.document_count == 0
                    else "Embedding provider not configured"
                )

        bm25_hits: list[dict[str, Any]] = []
        bm25_used = False
        if mode in ("hybrid", "bm25"):
            raw_bm25 = self.bm25.search(
                query_tokens=list(analysis.bm25_tokens),
                top_k=self.settings.rag_bm25_top_k,
                crop_filter=analysis.detected_crops or None,
                region_filter=analysis.detected_region,
            )
            bm25_hits = [
                h
                for h in raw_bm25
                if float(h.get("score", 0.0)) >= self.settings.rag_min_bm25_score
            ]
            bm25_used = True

        # Optional FlashRank reranker stays explicitly disabled unless benchmarked & toggled
        if self.settings.enable_flashrank:
            logger.info("FlashRank enabled flag set; Phase 2 baseline uses RRF ordering")

        if mode == "dense":
            candidates = dense_hits
        elif mode == "bm25":
            candidates = bm25_hits
        else:
            ranked_inputs = [lst for lst in (dense_hits, bm25_hits) if lst]
            candidates = (
                reciprocal_rank_fusion(ranked_inputs, rrf_k=self.settings.rag_rrf_k)
                if ranked_inputs
                else []
            )

        top_passages, had_injection = self._deduplicate_and_filter(
            candidates,
            max_passages=self.settings.rag_final_top_k,
        )

        if not top_passages:
            return RAGRetrievalResult(
                passages=[],
                retrieval_mode="abstained_no_evidence",
                grounded=False,
                semantic_used=semantic_used,
                bm25_used=bm25_used,
                semantic_error=semantic_error,
                had_prompt_injection=had_injection,
                detected_crops=analysis.detected_crops,
                detected_uncovered_crops=analysis.detected_uncovered_crops,
                detected_language=analysis.detected_language,
            )

        if semantic_used and bm25_used and dense_hits and bm25_hits:
            used_mode = "hybrid_rrf"
        elif semantic_used and dense_hits:
            used_mode = "dense_only"
        else:
            used_mode = "bm25_fallback" if semantic_error else "bm25_only"

        conflict_info = detect_source_conflicts(top_passages)

        return RAGRetrievalResult(
            passages=top_passages,
            retrieval_mode=used_mode,
            grounded=True,
            semantic_used=semantic_used,
            bm25_used=bm25_used,
            semantic_error=semantic_error,
            had_prompt_injection=had_injection,
            conflict_info=conflict_info,
            detected_crops=analysis.detected_crops,
            detected_uncovered_crops=analysis.detected_uncovered_crops,
            detected_language=analysis.detected_language,
        )
