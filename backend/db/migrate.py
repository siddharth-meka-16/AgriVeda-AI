"""Standalone CLI migration script: python -m backend.db.migrate."""

from __future__ import annotations

import asyncio
import sys

from backend.config import get_settings
from backend.db.migrations import apply_migrations


async def run_cli_migrations() -> int:
    """Validate storage configuration and apply pending SQLite migrations."""
    settings = get_settings()
    settings.validate_and_prepare_storage()
    version = await apply_migrations(settings.resolved_sqlite_path)
    return version


def main() -> int:
    try:
        version = asyncio.run(run_cli_migrations())
        print(f"AgriVeda SQLite migrations applied cleanly (schema_version={version}).")
        return 0
    except Exception as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
