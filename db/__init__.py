from pathlib import Path
import sqlite3

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
SEED_PATH = Path(__file__).resolve().parent / "seed.sql"


def connect_db(db_path: str | Path) -> sqlite3.Connection:
    # SQLite resets foreign_keys on every new connection, so keep this enabled here.
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(
    db_path: str | Path,
    schema_path: str | Path = SCHEMA_PATH,
    seed_path: str | Path | None = SEED_PATH,
) -> sqlite3.Connection:
    conn = connect_db(db_path)
    with open(schema_path, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    if seed_path is not None and Path(seed_path).exists():
        with open(seed_path, "r", encoding="utf-8") as f:
            conn.executescript(f.read())
    conn.commit()
    return conn
