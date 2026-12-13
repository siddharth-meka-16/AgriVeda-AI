"""Tests for embedded ChromaDB PersistentClient and production storage enforcement."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.config import Settings
from backend.services.chroma_service import ChromaService


@pytest.mark.asyncio
async def test_chroma_initializes_empty_with_metadata_and_no_default_embedder(
    tmp_path: Path,
) -> None:
    chroma_dir = tmp_path / "chroma_store"
    service = ChromaService(
        persist_path=chroma_dir,
        collection_base_name="agriveda_knowledge",
        collection_version="v1",
        embedding_model="gemini-embedding-001",
        embedding_dim=4,
    )
    info = await service.initialize()
    assert info.collection_name == "agriveda_knowledge_v1"
    assert info.collection_version == "v1"
    assert info.embedding_model == "gemini-embedding-001"
    assert info.embedding_dim == 4
    assert info.default_embedding_disabled is True
    assert info.corpus_checksum == "empty"
    assert info.document_count == 0

    # Dimension mismatch must fail loudly rather than passing through or invoking defaults.
    with pytest.raises(ValueError, match="dimensionality"):
        await service.upsert_explicit_embeddings(
            ids=["doc1"],
            documents=["Sample paddy chunk"],
            embeddings=[[0.1, 0.2]],
            metadatas=[{"source": "icar"}],
            corpus_checksum="abc",
            source_metadata=[{"title": "ICAR"}],
        )

    # Explicit matching dimensions persist across re-open on the same directory.
    count = await service.upsert_explicit_embeddings(
        ids=["doc1"],
        documents=["Paddy nursery irrigation note"],
        embeddings=[[0.1, 0.2, 0.3, 0.4]],
        metadatas=[{"source": "icar"}],
        corpus_checksum="sha256-real-corpus",
        source_metadata=[{"title": "ICAR Paddy Guide"}],
    )
    assert count == 1

    reopened = ChromaService(
        persist_path=chroma_dir,
        collection_base_name="agriveda_knowledge",
        collection_version="v1",
        embedding_model="gemini-embedding-001",
        embedding_dim=4,
    )
    reopened_info = await reopened.initialize()
    assert reopened_info.document_count == 1
    assert reopened_info.corpus_checksum == "sha256-real-corpus"
    assert reopened_info.source_metadata == [{"title": "ICAR Paddy Guide"}]


def test_production_storage_refuses_ephemeral_and_relative_paths(
    tmp_path: Path,
) -> None:
    import shutil

    from backend.config import PROJECT_ROOT

    # Default session secret in production is rejected.
    with pytest.raises(ValueError, match="SESSION_SECRET"):
        Settings(
            environment="production",
            allow_ephemeral_demo=False,
            data_dir=str(tmp_path / "persistent"),
        )

    # Relative dev path backend/data is rejected in production.
    rel_prod = Settings(
        environment="production",
        allow_ephemeral_demo=False,
        data_dir="backend/data",
        session_secret="strong-production-secret-value-0001",
    )
    with pytest.raises(RuntimeError, match="absolute persistent DATA_DIR"):
        rel_prod.validate_and_prepare_storage()

    # OS temp path is rejected as ephemeral in production.
    temp_prod = Settings(
        environment="production",
        allow_ephemeral_demo=False,
        data_dir=str(tmp_path / "ephemeral_tmp"),
        session_secret="strong-production-secret-value-0001",
    )
    with pytest.raises(RuntimeError, match="ephemeral temp path"):
        temp_prod.validate_and_prepare_storage()

    # Non-existent persistent mount (outside temp) is rejected rather than falling back.
    missing_mount = PROJECT_ROOT / "unmounted_var_data_test_nonexistent"
    missing_prod = Settings(
        environment="production",
        allow_ephemeral_demo=False,
        data_dir=str(missing_mount),
        session_secret="strong-production-secret-value-0001",
    )
    with pytest.raises(RuntimeError, match="does not exist"):
        missing_prod.validate_and_prepare_storage()

    # Existing writable non-temp persistent directory succeeds cleanly.
    mounted_dir = PROJECT_ROOT / ".tmp_test_var_data"
    mounted_dir.mkdir(parents=True, exist_ok=True)
    try:
        ok_prod = Settings(
            _env_file=None,
            environment="production",
            allow_ephemeral_demo=False,
            data_dir=str(mounted_dir),
            session_secret="strong-production-secret-value-0001",
        )
        ok_prod.validate_and_prepare_storage()
        assert ok_prod.resolved_sqlite_path.parent == mounted_dir.resolve()
        assert ok_prod.resolved_chroma_path == (mounted_dir / "chroma").resolve()
    finally:
        shutil.rmtree(mounted_dir, ignore_errors=True)

    # Explicit demonstration flag permits ephemeral setup intentionally.
    demo_prod = Settings(
        environment="production",
        allow_ephemeral_demo=True,
        data_dir=str(tmp_path / "demo_ephemeral"),
    )
    demo_prod.validate_and_prepare_storage()
    assert demo_prod.resolved_chroma_path.exists()
