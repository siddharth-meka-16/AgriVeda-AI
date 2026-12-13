"""Embedded ChromaDB PersistentClient service with explicit embeddings only.

Default ChromaDB embedding functions (e.g. onnxruntime/all-MiniLM) are
explicitly disabled (``embedding_function=None``). No fabricated agricultural
documents are ever populated here.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb


@dataclass(frozen=True)
class ChromaCollectionInfo:
    """Audit metadata describing the initialized ChromaDB collection."""

    collection_name: str
    collection_version: str
    embedding_model: str
    embedding_dim: int
    default_embedding_disabled: bool
    corpus_checksum: str
    source_metadata: list[dict[str, Any]]
    document_count: int


class ChromaService:
    """Async-safe wrapper around embedded ``chromadb.PersistentClient``."""

    def __init__(
        self,
        persist_path: Path,
        collection_base_name: str,
        collection_version: str,
        embedding_model: str,
        embedding_dim: int,
    ) -> None:
        self.persist_path = persist_path.resolve()
        self.collection_base_name = collection_base_name
        self.collection_version = collection_version
        self.full_collection_name = f"{collection_base_name}_{collection_version}"
        self.embedding_model = embedding_model
        self.embedding_dim = embedding_dim
        self._lock = asyncio.Lock()
        self._client: chromadb.ClientAPI | None = None
        self._collection: chromadb.Collection | None = None

    def _init_sync(self) -> ChromaCollectionInfo:
        self.persist_path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(self.persist_path))
        initial_metadata: dict[str, Any] = {
            "hnsw:space": "cosine",
            "collection_version": self.collection_version,
            "embedding_model": self.embedding_model,
            "embedding_dim": int(self.embedding_dim),
            "default_embedding_disabled": True,
            "corpus_checksum": "empty",
            "source_metadata": "[]",
        }
        # CRITICAL: embedding_function=None disables ChromaDB's default embedding function.
        # Only pre-computed explicit embeddings from the configured provider are accepted.
        self._collection = self._client.get_or_create_collection(
            name=self.full_collection_name,
            metadata=initial_metadata,
            embedding_function=None,
        )
        existing_meta = dict(self._collection.metadata or {})
        existing_model = str(existing_meta.get("embedding_model", self.embedding_model))
        existing_dim = int(existing_meta.get("embedding_dim", self.embedding_dim))
        if existing_model != self.embedding_model or existing_dim != int(self.embedding_dim):
            raise RuntimeError(
                f"Collection '{self.full_collection_name}' is bound to model="
                f"'{existing_model}' (dim={existing_dim}); refusing to mix model="
                f"'{self.embedding_model}' (dim={self.embedding_dim}). Create a separate collection."
            )
        return self._read_info_sync()

    def _read_info_sync(self) -> ChromaCollectionInfo:
        if self._collection is None:
            raise RuntimeError("ChromaDB collection is not initialized")
        meta = dict(self._collection.metadata or {})
        raw_sources = str(meta.get("source_metadata", "[]"))
        try:
            sources = json.loads(raw_sources)
            if not isinstance(sources, list):
                sources = []
        except json.JSONDecodeError:
            sources = []

        return ChromaCollectionInfo(
            collection_name=self._collection.name,
            collection_version=str(meta.get("collection_version", self.collection_version)),
            embedding_model=str(meta.get("embedding_model", self.embedding_model)),
            embedding_dim=int(meta.get("embedding_dim", self.embedding_dim)),
            default_embedding_disabled=bool(meta.get("default_embedding_disabled", True)),
            corpus_checksum=str(meta.get("corpus_checksum", "empty")),
            source_metadata=sources,
            document_count=int(self._collection.count()),
        )

    async def initialize(self) -> ChromaCollectionInfo:
        """Initialize PersistentClient and versioned collection off the event loop."""
        async with self._lock:
            return await asyncio.to_thread(self._init_sync)

    async def info(self) -> ChromaCollectionInfo:
        """Read current collection metadata and count off the event loop."""
        async with self._lock:
            return await asyncio.to_thread(self._read_info_sync)

    async def upsert_explicit_embeddings(
        self,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict[str, Any]],
        corpus_checksum: str,
        source_metadata: list[dict[str, Any]],
    ) -> int:
        """Upsert pre-embedded chunks with explicit embedding vectors only.

        Rejects empty vectors or mismatched dimensionality before calling Chroma.
        """
        if not ids or not (len(ids) == len(documents) == len(embeddings) == len(metadatas)):
            raise ValueError("ids, documents, embeddings, and metadatas must share non-empty length")
        for vec in embeddings:
            if len(vec) != self.embedding_dim:
                raise ValueError(
                    f"Embedding dimensionality {len(vec)} != configured {self.embedding_dim}"
                )

        def _write() -> int:
            if self._collection is None:
                raise RuntimeError("ChromaDB collection is not initialized")
            self._collection.upsert(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
            )
            updated_meta = {
                "collection_version": self.collection_version,
                "embedding_model": self.embedding_model,
                "embedding_dim": int(self.embedding_dim),
                "default_embedding_disabled": True,
                "corpus_checksum": corpus_checksum,
                "source_metadata": json.dumps(source_metadata, ensure_ascii=False),
            }
            self._collection.modify(metadata=updated_meta)
            return int(self._collection.count())

        async with self._lock:
            return await asyncio.to_thread(_write)

    async def query_explicit_embedding(
        self,
        query_embedding: list[float],
        top_k: int = 10,
        where: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Query ChromaDB strictly using an explicit embedding vector."""
        if len(query_embedding) != self.embedding_dim:
            raise ValueError(
                f"Query embedding dimensionality {len(query_embedding)} != {self.embedding_dim}"
            )

        def _query() -> list[dict[str, Any]]:
            if self._collection is None:
                raise RuntimeError("ChromaDB collection is not initialized")
            total = int(self._collection.count())
            if total == 0:
                return []
            kwargs: dict[str, Any] = {
                "query_embeddings": [query_embedding],
                "n_results": min(top_k, total),
                "include": ["documents", "metadatas", "distances"],
            }
            if where:
                kwargs["where"] = where
            res = self._collection.query(**kwargs)
            ids = (res.get("ids") or [[]])[0]
            docs = (res.get("documents") or [[]])[0]
            metas = (res.get("metadatas") or [[]])[0]
            dists = (res.get("distances") or [[]])[0]
            results: list[dict[str, Any]] = []
            for idx, cid in enumerate(ids):
                dist = float(dists[idx]) if idx < len(dists) else 1.0
                # For cosine space, similarity ~= 1.0 - distance.
                sim = max(0.0, 1.0 - dist)
                results.append(
                    {
                        "chunk_id": str(cid),
                        "text": str(docs[idx]) if idx < len(docs) else "",
                        "metadata": dict(metas[idx]) if idx < len(metas) and metas[idx] else {},
                        "score": sim,
                        "distance": dist,
                    }
                )
            return results

        async with self._lock:
            return await asyncio.to_thread(_query)

    async def list_ids(self) -> list[str]:
        """Return all stored chunk IDs in this collection."""

        def _get_ids() -> list[str]:
            if self._collection is None:
                raise RuntimeError("ChromaDB collection is not initialized")
            res = self._collection.get(include=[])
            return [str(cid) for cid in (res.get("ids") or [])]

        async with self._lock:
            return await asyncio.to_thread(_get_ids)

    async def delete_ids(self, ids: list[str]) -> None:
        """Delete stale chunk IDs during idempotent index reconciliation."""
        if not ids:
            return

        def _delete() -> None:
            if self._collection is None:
                raise RuntimeError("ChromaDB collection is not initialized")
            self._collection.delete(ids=ids)

        async with self._lock:
            await asyncio.to_thread(_delete)
