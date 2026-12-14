"""Versioned idempotent SQLite migration runner."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


@dataclass(frozen=True)
class MigrationFile:
    """Represents a versioned SQL migration script."""

    version: int
    name: str
    path: Path
    checksum: str


def discover_migrations(migrations_dir: Path = MIGRATIONS_DIR) -> list[MigrationFile]:
    """Load and sort numbered ``NNN_name.sql`` migration scripts."""
    items: list[MigrationFile] = []
    for path in sorted(migrations_dir.glob("*.sql")):
        prefix, _, rest = path.stem.partition("_")
        if not prefix.isdigit() or not rest:
            raise ValueError(f"Invalid migration filename format: {path.name}")
        sql_bytes = path.read_bytes().replace(b"\r\n", b"\n")
        checksum = hashlib.sha256(sql_bytes).hexdigest()
        items.append(
            MigrationFile(
                version=int(prefix),
                name=path.name,
                path=path,
                checksum=checksum,
            )
        )
    versions = [m.version for m in items]
    if len(versions) != len(set(versions)):
        raise ValueError("Duplicate SQLite migration version numbers detected")
    return items


CURRENT_SCHEMA_VERSION: int = max(
    (m.version for m in discover_migrations()),
    default=0,
)


async def configure_connection(conn: aiosqlite.Connection) -> None:
    """Apply required PRAGMAs to every opened SQLite connection."""
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL;")
    await conn.execute("PRAGMA foreign_keys=ON;")
    await conn.execute("PRAGMA busy_timeout=5000;")
    await conn.execute("PRAGMA synchronous=NORMAL;")


async def apply_migrations(
    db_path: Path, migrations_dir: Path = MIGRATIONS_DIR
) -> int:
    """Idempotently apply pending SQL migrations without overwriting existing data.

    Returns the highest applied schema version.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    migrations = discover_migrations(migrations_dir)

    async with aiosqlite.connect(str(db_path)) as conn:
        await configure_connection(conn)
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                checksum TEXT NOT NULL,
                applied_at TEXT NOT NULL
            );
            """
        )
        await conn.commit()

        async with conn.execute(
            "SELECT version, checksum FROM schema_migrations ORDER BY version ASC"
        ) as cursor:
            rows = await cursor.fetchall()
        applied = {int(row["version"]): str(row["checksum"]) for row in rows}

        for migration in migrations:
            if migration.version in applied:
                if applied[migration.version] != migration.checksum:
                    raise RuntimeError(
                        f"Checksum mismatch for already-applied migration {migration.name}"
                    )
                continue

            sql_text = migration.path.read_text(encoding="utf-8")
            now_iso = datetime.now(timezone.utc).isoformat()
            # Execute DDL/DML statements in one explicit transaction without implicit commits.
            raw_statements = [stmt.strip() for stmt in sql_text.split(";") if stmt.strip()]
            toggles_fk = any(s.upper().startswith("PRAGMA FOREIGN_KEYS=OFF") for s in raw_statements)
            statements = [
                s for s in raw_statements if not s.upper().startswith("PRAGMA FOREIGN_KEYS=")
            ]
            if toggles_fk:
                await conn.execute("PRAGMA foreign_keys=OFF;")
            await conn.execute("BEGIN IMMEDIATE;")
            try:
                for stmt in statements:
                    await conn.execute(stmt)
                await conn.execute(
                    """
                    INSERT INTO schema_migrations (version, name, checksum, applied_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (migration.version, migration.name, migration.checksum, now_iso),
                )
                await conn.commit()
            except Exception:
                await conn.rollback()
                raise
            finally:
                if toggles_fk:
                    await conn.execute("PRAGMA foreign_keys=ON;")

        async with conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS max_ver FROM schema_migrations"
        ) as cursor:
            row = await cursor.fetchone()
        return int(row["max_ver"]) if row else 0
