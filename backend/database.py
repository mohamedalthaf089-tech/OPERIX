import os
import sqlite3
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from hosting import ON_VERCEL

# On Vercel, /tmp is the only folder that can be written to.
DEFAULT_DB_PATH = Path("/tmp/operix.db") if ON_VERCEL else Path(__file__).parent / "operix.db"
DB_PATH = Path(os.environ.get("OPERIX_DB_PATH", DEFAULT_DB_PATH))
SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def fold(text: str) -> str:
    """The text without differences in capitals, spacing or how an accent is stored, for comparing and searching."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _contains(search: str, *texts: Optional[str]) -> bool:
    wanted = fold(search)
    return any(wanted in fold(text or "") for text in texts)


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # For searches: LOWER() only knows the letters A to Z, and LIKE takes % and _ as "anything".
    conn.create_function("contains", -1, _contains, deterministic=True)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with db_session() as conn:
        conn.executescript(schema_sql)
