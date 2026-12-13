"""Consistent online backup & verified restore utility for AgriVeda SQLite + ChromaDB.

Usage:
    python -m scripts.backup_data backup --dest backups/latest
    python -m scripts.backup_data restore --src backups/latest --force
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import PROJECT_ROOT, Settings, get_settings


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def backup_sqlite_online(
    source_db: Path,
    dest_db: Path,
    *,
    check_schema_migrations: bool = True,
) -> dict[str, Any]:
    """Create a transactionally consistent SQLite snapshot using the C backup API.

    Safe even while WAL mode has active readers/writers (unlike raw file copy).
    """
    if not source_db.is_file():
        raise FileNotFoundError(f"SQLite source database not found: {source_db}")
    dest_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest_db.with_suffix(".db.tmp")
    if tmp_dest.exists():
        tmp_dest.unlink()

    src_conn = sqlite3.connect(f"file:{source_db}?mode=ro", uri=True, timeout=10.0)
    dst_conn = sqlite3.connect(str(tmp_dest))
    try:
        src_conn.backup(dst_conn, pages=256, sleep=0.05)
        dst_conn.commit()
        check_row = dst_conn.execute("PRAGMA integrity_check;").fetchone()
        integrity = str(check_row[0]) if check_row else "unknown"
        if integrity.lower() != "ok":
            raise RuntimeError(f"Backup SQLite integrity_check failed: {integrity}")
        schema_version = 0
        if check_schema_migrations:
            schema_row = dst_conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM schema_migrations;"
            ).fetchone()
            schema_version = int(schema_row[0]) if schema_row else 0
    finally:
        dst_conn.close()
        src_conn.close()

    tmp_dest.replace(dest_db)
    return {
        "file": dest_db.name,
        "size_bytes": dest_db.stat().st_size,
        "sha256": _sha256_file(dest_db),
        "integrity_check": "ok",
        "schema_version": schema_version,
    }


def _snapshot_chroma_and_knowledge(
    chroma_dir: Path,
    knowledge_dir: Path,
    dest_dir: Path,
    collection_version: str,
) -> dict[str, Any]:
    """Snapshot ChromaDB collection files (via SQLite online backup for chroma.sqlite3) + knowledge artifacts."""
    chroma_dest = dest_dir / "chroma"
    chroma_dest.mkdir(parents=True, exist_ok=True)
    chroma_files: list[dict[str, Any]] = []

    if chroma_dir.is_dir():
        chroma_sqlite = chroma_dir / "chroma.sqlite3"
        if chroma_sqlite.is_file():
            meta = backup_sqlite_online(
                chroma_sqlite,
                chroma_dest / "chroma.sqlite3",
                check_schema_migrations=False,
            )
            chroma_files.append({"rel_path": "chroma.sqlite3", "sha256": meta["sha256"]})
        for path in sorted(chroma_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(chroma_dir).as_posix()
            if rel.startswith("chroma.sqlite3"):
                continue
            target = chroma_dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            chroma_files.append({"rel_path": rel, "sha256": _sha256_file(target)})

    artifacts_dest = dest_dir / "knowledge_artifacts"
    artifacts_dest.mkdir(parents=True, exist_ok=True)
    artifact_entries: list[dict[str, Any]] = []
    for rel_src in (
        Path("sources_manifest.json"),
        Path("processed") / f"corpus_{collection_version}.json",
    ):
        src_file = knowledge_dir / rel_src
        if src_file.is_file():
            dst_file = artifacts_dest / rel_src.name
            shutil.copy2(src_file, dst_file)
            artifact_entries.append(
                {
                    "name": rel_src.as_posix(),
                    "backup_file": rel_src.name,
                    "sha256": _sha256_file(dst_file),
                    "size_bytes": dst_file.stat().st_size,
                }
            )

    return {
        "chroma_files": chroma_files,
        "knowledge_artifacts": artifact_entries,
    }


def create_backup(
    dest_dir: Path,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Create a consistent backup bundle of AgriVeda SQLite + ChromaDB + knowledge artifacts."""
    cfg = settings or get_settings()
    dest = dest_dir.resolve()
    dest.mkdir(parents=True, exist_ok=True)

    sqlite_meta = backup_sqlite_online(cfg.resolved_sqlite_path, dest / "agriveda.db")
    knowledge_root = (
        Path(cfg.knowledge_dir)
        if Path(cfg.knowledge_dir).is_absolute()
        else (PROJECT_ROOT / cfg.knowledge_dir).resolve()
    )
    chroma_meta = _snapshot_chroma_and_knowledge(
        chroma_dir=cfg.resolved_chroma_path,
        knowledge_dir=knowledge_root,
        dest_dir=dest,
        collection_version=cfg.chroma_collection_version,
    )

    manifest = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": cfg.environment,
        "embedding_model": cfg.gemini_embed_model,
        "embedding_dim": cfg.gemini_embed_dim,
        "collection_version": cfg.chroma_collection_version,
        "sqlite": sqlite_meta,
        "chroma": chroma_meta,
    }
    manifest_path = dest / "backup_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def verify_and_restore_backup(
    src_dir: Path,
    target_sqlite_path: Path,
    target_chroma_dir: Path,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Verify backup manifest checksums & SQLite integrity before restoring cleanly."""
    src = src_dir.resolve()
    manifest_path = src / "backup_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Backup manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    sqlite_info = manifest["sqlite"]
    backup_db = src / str(sqlite_info["file"])
    if not backup_db.is_file():
        raise FileNotFoundError(f"Backup SQLite file missing: {backup_db}")
    actual_sha = _sha256_file(backup_db)
    if actual_sha != sqlite_info["sha256"]:
        raise RuntimeError("Backup SQLite SHA-256 verification failed")

    conn = sqlite3.connect(f"file:{backup_db}?mode=ro", uri=True)
    try:
        chk = conn.execute("PRAGMA integrity_check;").fetchone()
        if not chk or str(chk[0]).lower() != "ok":
            raise RuntimeError("Backup SQLite integrity_check failed")
    finally:
        conn.close()

    chroma_src = src / "chroma"
    for item in manifest.get("chroma", {}).get("chroma_files", []):
        rel = str(item["rel_path"])
        fpath = chroma_src / rel
        if not fpath.is_file() or _sha256_file(fpath) != item["sha256"]:
            raise RuntimeError(f"Backup Chroma file failed checksum verification: {rel}")

    if not force and (target_sqlite_path.exists() or any(target_chroma_dir.glob("*"))):
        raise RuntimeError(
            "Target storage already contains data; pass force=True (--force) to overwrite"
        )

    target_sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    for wal_suffix in ("-wal", "-shm"):
        stale = Path(f"{target_sqlite_path}{wal_suffix}")
        if stale.exists():
            stale.unlink()
    backup_sqlite_online(
        backup_db,
        target_sqlite_path,
        check_schema_migrations=True,
    )

    if target_chroma_dir.exists():
        shutil.rmtree(target_chroma_dir)
    if chroma_src.is_dir():
        shutil.copytree(chroma_src, target_chroma_dir)
    else:
        target_chroma_dir.mkdir(parents=True, exist_ok=True)

    return {
        "restored_sqlite": str(target_sqlite_path),
        "restored_chroma": str(target_chroma_dir),
        "schema_version": sqlite_info.get("schema_version", 0),
        "embedding_model": manifest.get("embedding_model"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AgriVeda SQLite + ChromaDB online backup/restore")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bak = sub.add_parser("backup", help="Create verified online backup")
    p_bak.add_argument("--dest", required=True, help="Backup destination directory")

    p_res = sub.add_parser("restore", help="Verify and restore backup")
    p_res.add_argument("--src", required=True, help="Backup source directory")
    p_res.add_argument("--force", action="store_true", help="Overwrite existing storage")

    args = parser.parse_args()
    settings = get_settings()
    if args.cmd == "backup":
        res = create_backup(Path(args.dest), settings=settings)
        print(json.dumps(res, indent=2))
    else:
        res = verify_and_restore_backup(
            Path(args.src),
            settings.resolved_sqlite_path,
            settings.resolved_chroma_path,
            force=args.force,
        )
        print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
