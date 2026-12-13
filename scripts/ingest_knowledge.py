"""Offline ingestion pipeline for AgriVeda official agricultural knowledge guides.

Usage:
    python -m scripts.ingest_knowledge [--refresh-downloads] [--force] [--skip-embeddings]
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from pypdf import PdfReader

from backend.adapters.gemini import GeminiAdapter, ProviderAdapterError
from backend.config import PROJECT_ROOT, Settings, get_settings
from backend.services.bm25 import BM25Index
from backend.services.chroma_service import ChromaService
from backend.services.rag_text import (
    RawSection,
    chunk_sections,
    clean_html_to_text,
    normalize_unicode,
    tokenize_for_bm25,
)

REQUIRED_MANIFEST_FIELDS = (
    "source_id",
    "title",
    "friendly_name",
    "institution",
    "crop",
    "region",
    "topic",
    "language",
    "format",
    "url",
)


def _model_slug(model_name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", model_name.lower()).strip("_")


def _extract_pdf_sections(
    pdf_path: Path,
) -> tuple[list[RawSection], str | None]:
    """Extract clean page-by-page text from an official PDF and explicit creation date if present."""
    reader = PdfReader(str(pdf_path))
    sections: list[RawSection] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = normalize_unicode(page.extract_text() or "")
        if text:
            first_line = text.splitlines()[0][:80] if text.splitlines() else ""
            sections.append(
                RawSection(
                    text=text,
                    page_number=idx,
                    section_heading=first_line,
                )
            )

    pub_date: str | None = None
    pdf_meta = reader.metadata or {}
    raw_date = str(pdf_meta.get("/CreationDate") or pdf_meta.get("/ModDate") or "")
    # Parse strict PDF date format e.g. D:20140612... without guessing
    match = re.search(r"D:(\d{4})(\d{2})(\d{2})", raw_date)
    if match:
        year, month, day = match.groups()
        if 1990 <= int(year) <= 2030 and 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
            pub_date = f"{year}-{month}-{day}"

    return sections, pub_date


def _extract_html_sections(html_path: Path) -> list[RawSection]:
    raw_html = html_path.read_text(encoding="utf-8", errors="replace")
    cleaned = clean_html_to_text(raw_html)
    if not cleaned:
        return []
    first_line = cleaned.splitlines()[0][:80] if cleaned.splitlines() else ""
    return [RawSection(text=cleaned, page_number=None, section_heading=first_line)]


async def fetch_source_file(
    source: dict[str, Any],
    raw_dir: Path,
    client: httpx.AsyncClient,
    refresh: bool = False,
) -> tuple[Path | None, str | None, str | None]:
    """Download or reuse cached source binary, returning ``(path, sha256, error)``."""
    ext = ".pdf" if source["format"] == "pdf" else ".html"
    dest = raw_dir / f"{source['source_id']}{ext}"
    if dest.is_file() and dest.stat().st_size > 0 and not refresh:
        digest = hashlib.sha256(dest.read_bytes()).hexdigest()
        return dest, digest, None

    try:
        resp = await client.get(source["url"], follow_redirects=True)
        if resp.status_code != 200 or not resp.content:
            return None, None, f"HTTP {resp.status_code}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(resp.content)
        digest = hashlib.sha256(resp.content).hexdigest()
        return dest, digest, None
    except httpx.HTTPError as exc:
        return None, None, f"{type(exc).__name__}"


def validate_manifest_source(source: dict[str, Any]) -> None:
    """Validate mandatory manifest fields cleanly before ingestion."""
    for field_name in REQUIRED_MANIFEST_FIELDS:
        val = source.get(field_name)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Manifest source missing required field '{field_name}': {source}")
    if source["format"] not in ("pdf", "html"):
        raise ValueError(f"Unsupported source format '{source['format']}' for {source['source_id']}")


async def run_ingestion(
    settings: Settings,
    manifest_path: Path | None = None,
    refresh_downloads: bool = False,
    force_reindex: bool = False,
    skip_embeddings: bool = False,
    verify_ssl: bool = False,
) -> dict[str, Any]:
    """Execute full idempotent offline ingestion and optional ChromaDB indexing."""
    settings.validate_and_prepare_storage()
    knowledge_root = (
        Path(settings.knowledge_dir)
        if Path(settings.knowledge_dir).is_absolute()
        else (PROJECT_ROOT / settings.knowledge_dir).resolve()
    )
    manifest_file = manifest_path or (knowledge_root / "sources_manifest.json")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))

    raw_dir = knowledge_root / "raw"
    processed_dir = knowledge_root / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)

    collection_version = str(manifest.get("manifest_version") or settings.chroma_collection_version)
    corpus_file = processed_dir / f"corpus_{collection_version}.json"
    report_file = knowledge_root / "ingestion_report.json"

    retrieval_date = datetime.now(timezone.utc).date().isoformat()
    all_chunks: list[dict[str, Any]] = []
    source_records: list[dict[str, Any]] = []
    failed_sources: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=30.0, verify=verify_ssl) as client:
        for src in manifest.get("sources", []):
            validate_manifest_source(src)
            local_path, doc_checksum, fetch_err = await fetch_source_file(
                src, raw_dir, client, refresh=refresh_downloads
            )
            if local_path is None or doc_checksum is None:
                failed_sources.append(
                    {
                        "source_id": src["source_id"],
                        "url": src["url"],
                        "error": fetch_err or "download_failed",
                    }
                )
                continue

            if src["format"] == "pdf":
                sections, pdf_pub_date = _extract_pdf_sections(local_path)
            else:
                sections = _extract_html_sections(local_path)
                pdf_pub_date = None

            pub_date = src.get("publication_date") or pdf_pub_date
            chunks = chunk_sections(
                source_id=src["source_id"],
                sections=sections,
                target_tokens=settings.rag_chunk_tokens,
                overlap_tokens=settings.rag_chunk_overlap_tokens,
            )

            for chunk in chunks:
                # Chroma scalar metadata permits only str, int, float, bool (no None).
                metadata: dict[str, Any] = {
                    "source_id": src["source_id"],
                    "title": src["title"],
                    "friendly_name": src["friendly_name"],
                    "institution": src["institution"],
                    "crop": src["crop"],
                    "region": src["region"],
                    "topic": src["topic"],
                    "language": src["language"],
                    "url": src["url"],
                    "retrieval_date": retrieval_date,
                    "doc_checksum": doc_checksum,
                    "content_hash": chunk.content_hash,
                    "token_count": chunk.token_count,
                }
                if chunk.page_number is not None:
                    metadata["page"] = int(chunk.page_number)
                if pub_date:
                    metadata["publication_date"] = str(pub_date)

                meta_tokens = tokenize_for_bm25(
                    f"{src['title']} {src['crop']} {src['topic']} {src['region']}"
                )
                body_tokens = tokenize_for_bm25(chunk.text)
                all_chunks.append(
                    {
                        "chunk_id": chunk.chunk_id,
                        "text": chunk.text,
                        "metadata": metadata,
                        "bm25_tokens": meta_tokens + body_tokens,
                    }
                )

            source_records.append(
                {
                    "source_id": src["source_id"],
                    "title": src["title"],
                    "friendly_name": src["friendly_name"],
                    "crop": src["crop"],
                    "region": src["region"],
                    "url": src["url"],
                    "publication_date": pub_date,
                    "retrieval_date": retrieval_date,
                    "doc_checksum": doc_checksum,
                    "chunk_count": len(chunks),
                }
            )

    # Deduplicate chunk IDs deterministically while preserving order
    unique_chunks_map: dict[str, dict[str, Any]] = {}
    for item in all_chunks:
        unique_chunks_map.setdefault(item["chunk_id"], item)
    final_chunks = list(unique_chunks_map.values())

    corpus_hash_input = json.dumps(
        [(c["chunk_id"], c["metadata"]["content_hash"]) for c in final_chunks],
        sort_keys=True,
    )
    corpus_checksum = hashlib.sha256(corpus_hash_input.encode("utf-8")).hexdigest()

    corpus_payload = {
        "collection_version": collection_version,
        "corpus_checksum": corpus_checksum,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_count": len(source_records),
        "chunk_count": len(final_chunks),
        "sources": source_records,
        "chunks": final_chunks,
    }
    corpus_file.write_text(
        json.dumps(corpus_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Verify BM25 index loads cleanly from written corpus
    bm25 = BM25Index.from_json_file(corpus_file)

    # Optional Gemini dense embedding generation -> separate model-bound Chroma collection
    collection_name_base = f"{settings.chroma_collection_name}_{_model_slug(settings.gemini_embed_model)}"
    chroma = ChromaService(
        persist_path=settings.resolved_chroma_path,
        collection_base_name=collection_name_base,
        collection_version=collection_version,
        embedding_model=settings.gemini_embed_model,
        embedding_dim=settings.gemini_embed_dim,
    )
    chroma_info = await chroma.initialize()
    dense_status = "skipped"
    dense_error: str | None = None

    gemini = GeminiAdapter(settings)
    if skip_embeddings:
        dense_status = "skipped_by_flag"
    elif not gemini.is_configured():
        dense_status = "pending_api_key"
        dense_error = "GEMINI_API_KEY not configured; BM25 corpus prepared, Chroma dense index empty"
    elif not final_chunks:
        dense_status = "empty_corpus"
    elif (
        not force_reindex
        and chroma_info.corpus_checksum == corpus_checksum
        and chroma_info.document_count == len(final_chunks)
    ):
        dense_status = "up_to_date"
    else:
        try:
            batch_size = 20
            all_ids = [c["chunk_id"] for c in final_chunks]
            all_docs = [c["text"] for c in final_chunks]
            all_metas = [c["metadata"] for c in final_chunks]
            all_vectors: list[list[float]] = []
            for start in range(0, len(all_docs), batch_size):
                batch_texts = all_docs[start : start + batch_size]
                batch_vecs: list[list[float]] | None = None
                for attempt in range(4):
                    try:
                        batch_vecs = await gemini.embed_batch(
                            batch_texts, task_type="RETRIEVAL_DOCUMENT"
                        )
                        break
                    except ProviderAdapterError as exc:
                        if "429" in str(exc) and attempt < 3:
                            await asyncio.sleep(15.0 * (attempt + 1))
                            continue
                        raise
                assert batch_vecs is not None
                all_vectors.extend(batch_vecs)
                if start + batch_size < len(all_docs):
                    await asyncio.sleep(1.2)

            existing_ids = set(await chroma.list_ids())
            stale_ids = sorted(existing_ids - set(all_ids))
            if stale_ids:
                await chroma.delete_ids(stale_ids)

            for start in range(0, len(all_ids), batch_size):
                await chroma.upsert_explicit_embeddings(
                    ids=all_ids[start : start + batch_size],
                    documents=all_docs[start : start + batch_size],
                    embeddings=all_vectors[start : start + batch_size],
                    metadatas=all_metas[start : start + batch_size],
                    corpus_checksum=corpus_checksum,
                    source_metadata=[
                        {
                            "source_id": s["source_id"],
                            "friendly_name": s["friendly_name"],
                            "crop": s["crop"],
                            "doc_checksum": s["doc_checksum"],
                        }
                        for s in source_records
                    ],
                )
            chroma_info = await chroma.info()
            if chroma_info.document_count != len(final_chunks):
                raise RuntimeError(
                    f"Chroma index integrity mismatch: {chroma_info.document_count} != {len(final_chunks)}"
                )
            dense_status = "indexed"
        except (ProviderAdapterError, RuntimeError, ValueError) as exc:
            dense_status = "embedding_failed"
            dense_error = str(exc)

    report = {
        "collection_version": collection_version,
        "corpus_checksum": corpus_checksum,
        "corpus_file": str(corpus_file.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "sources_ingested": len(source_records),
        "sources_failed": failed_sources,
        "missing_or_inaccessible": manifest.get("missing_or_inaccessible", []),
        "bm25_chunk_count": bm25.document_count,
        "chroma_collection": chroma_info.collection_name,
        "chroma_embedding_model": chroma_info.embedding_model,
        "chroma_embedding_dim": chroma_info.embedding_dim,
        "chroma_document_count": chroma_info.document_count,
        "dense_index_status": dense_status,
        "dense_error": dense_error,
        "sources": source_records,
    }
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="AgriVeda offline agricultural knowledge ingestion")
    parser.add_argument("--refresh-downloads", action="store_true", help="Re-download official sources")
    parser.add_argument("--force", action="store_true", help="Force Chroma re-embedding")
    parser.add_argument("--skip-embeddings", action="store_true", help="Prepare BM25 corpus only")
    args = parser.parse_args()

    settings = get_settings()
    report = asyncio.run(
        run_ingestion(
            settings=settings,
            refresh_downloads=args.refresh_downloads,
            force_reindex=args.force,
            skip_embeddings=args.skip_embeddings,
        )
    )
    print(
        json.dumps(
            {
                "sources_ingested": report["sources_ingested"],
                "sources_failed": len(report["sources_failed"]),
                "bm25_chunk_count": report["bm25_chunk_count"],
                "chroma_collection": report["chroma_collection"],
                "chroma_document_count": report["chroma_document_count"],
                "dense_index_status": report["dense_index_status"],
                "dense_error": report["dense_error"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
