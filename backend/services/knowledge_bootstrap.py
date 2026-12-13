"""Knowledge directory initialization and ChromaDB reconstruction from bundled corpus."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from pathlib import Path
from typing import Any

from backend.adapters.gemini import GeminiAdapter, ProviderAdapterError
from backend.config import PROJECT_ROOT, Settings
from backend.services.chroma_service import ChromaService

logger = logging.getLogger("agriveda.bootstrap")


def resolve_and_sync_knowledge_dir(settings: Settings) -> Path:
    """Resolve knowledge directory, syncing bundled manifest/corpus to persistent path if missing.

    Never overwrites existing files inside ``KNOWLEDGE_DIR``.
    """
    bundled = (PROJECT_ROOT / "knowledge").resolve()
    configured_raw = Path(settings.knowledge_dir)
    target = configured_raw.resolve() if configured_raw.is_absolute() else (PROJECT_ROOT / configured_raw).resolve()

    if target == bundled:
        return target

    version = settings.chroma_collection_version
    target_corpus = target / "processed" / f"corpus_{version}.json"
    bundled_corpus = bundled / "processed" / f"corpus_{version}.json"
    bundled_manifest = bundled / "sources_manifest.json"

    try:
        (target / "processed").mkdir(parents=True, exist_ok=True)
        if bundled_manifest.is_file() and not (target / "sources_manifest.json").exists():
            shutil.copy2(bundled_manifest, target / "sources_manifest.json")
        if bundled_corpus.is_file() and not target_corpus.exists():
            shutil.copy2(bundled_corpus, target_corpus)
    except OSError as exc:
        logger.warning("Could not sync bundled knowledge artifacts to %s: %s", target, exc)
        return bundled if bundled_corpus.is_file() else target

    return target if target_corpus.is_file() else bundled


async def reconstruct_chroma_from_corpus(
    *,
    chroma: ChromaService,
    corpus_path: Path,
    gemini: GeminiAdapter,
    batch_size: int = 20,
) -> dict[str, Any]:
    """Rebuild empty/stale ChromaDB vectors purely from approved bundled ``corpus_<ver>.json``."""
    if not corpus_path.is_file():
        return {"status": "corpus_missing", "indexed": 0}
    if not gemini.is_configured():
        return {"status": "skipped_no_api_key", "indexed": 0}

    data = json.loads(corpus_path.read_text(encoding="utf-8"))
    chunks = data.get("chunks") if isinstance(data, dict) else None
    if not isinstance(chunks, list) or not chunks:
        return {"status": "corpus_empty", "indexed": 0}

    corpus_checksum = str(data.get("corpus_checksum") or "")
    sources = data.get("sources") or []
    info = await chroma.info()
    if info.document_count == len(chunks) and info.corpus_checksum == corpus_checksum:
        return {"status": "already_up_to_date", "indexed": info.document_count}

    source_meta = [
        {
            "source_id": str(s.get("source_id", "")),
            "friendly_name": str(s.get("friendly_name", "")),
            "crop": str(s.get("crop", "")),
            "doc_checksum": str(s.get("doc_checksum", "")),
        }
        for s in sources
        if isinstance(s, dict)
    ]

    all_ids = [str(c["chunk_id"]) for c in chunks]
    all_docs = [str(c["text"]) for c in chunks]
    all_metas = [dict(c.get("metadata") or {}) for c in chunks]

    existing_ids = set(await chroma.list_ids())
    stale_ids = sorted(existing_ids - set(all_ids))
    if stale_ids:
        await chroma.delete_ids(stale_ids)

    total_indexed = 0
    for start in range(0, len(all_docs), batch_size):
        batch_docs = all_docs[start : start + batch_size]
        batch_vecs: list[list[float]] | None = None
        for attempt in range(3):
            try:
                batch_vecs = await gemini.embed_batch(
                    batch_docs,
                    task_type="RETRIEVAL_DOCUMENT",
                )
                break
            except ProviderAdapterError as exc:
                if exc.status_code == 429 and attempt < 2:
                    await asyncio.sleep(exc.retry_after if exc.retry_after is not None else 5.0 * (attempt + 1))
                    continue
                raise
        assert batch_vecs is not None
        total_indexed = await chroma.upsert_explicit_embeddings(
            ids=all_ids[start : start + batch_size],
            documents=batch_docs,
            embeddings=batch_vecs,
            metadatas=all_metas[start : start + batch_size],
            corpus_checksum=corpus_checksum,
            source_metadata=source_meta,
        )
        if start + batch_size < len(all_docs):
            await asyncio.sleep(0.5)

    logger.info(
        "Reconstructed ChromaDB collection '%s' with %d chunks from %s",
        chroma.full_collection_name,
        total_indexed,
        corpus_path.name,
    )
    return {"status": "reconstructed", "indexed": total_indexed}
