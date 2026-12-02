"""SQLite của phần mềm (data/inbox.db): bảng social_posts (lasi.social) và ai_usage (lasi.costs)."""
import os
import sqlite3

from lasi import paths


def connect() -> sqlite3.Connection:
    os.makedirs(paths.DATA, exist_ok=True)
    db = sqlite3.connect(str(paths.DB), timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    return db
