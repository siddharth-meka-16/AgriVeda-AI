"""SQLite persistence layer and versioned migrations for AgriVeda."""

from backend.db.migrations import CURRENT_SCHEMA_VERSION, apply_migrations
from backend.db.sqlite import DatabaseManager, SQLiteRepository

__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "DatabaseManager",
    "SQLiteRepository",
    "apply_migrations",
]
