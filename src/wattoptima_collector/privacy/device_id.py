"""Keep a locally generated device ID stable across sessions and launches."""

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4


def load_device_id(path: Path) -> UUID:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(path)) as database, database:
            database.execute("""
                CREATE TABLE IF NOT EXISTS identity (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    device_id TEXT NOT NULL
                )
                """)
            database.execute(
                "INSERT OR IGNORE INTO identity VALUES (1, ?)", (str(uuid4()),)
            )
            row, = database.execute("SELECT device_id FROM identity WHERE singleton = 1")
            identifier = UUID(row[0])
            if identifier.version != 4:
                raise ValueError("Invalid device ID")
    except (sqlite3.Error, ValueError) as exc:
        raise OSError(f"Could not read or create the local device ID at {path}: {exc}") from exc
    return identifier
