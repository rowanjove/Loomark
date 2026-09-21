import logging
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from typing import Generator, Optional

from engine.config import SCHEMA_VERSION, CRAWL_LOG_KEEP, get_db_path

logger = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_db_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Create a connection with WAL mode and row factory."""
    path = db_path if db_path is not None else get_db_path()
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


@contextmanager
def get_db(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    conn = get_db_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1;",
        (table,),
    ).fetchone()
    return bool(row)


def _column_names(conn: sqlite3.Connection, table: str) -> set:
    if not _table_exists(conn, table):
        return set()
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table});").fetchall()}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    if column not in _column_names(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl};")
        logger.info("Added column %s.%s", table, column)


def migrate_schema(conn: sqlite3.Connection) -> None:
    """Idempotent schema upgrades. Always safe to run on existing databases."""
    if _table_exists(conn, "monitor_schedules"):
        _ensure_column(
            conn,
            "monitor_schedules",
            "schedule_type",
            "schedule_type TEXT NOT NULL DEFAULT 'interval'",
        )
        _ensure_column(
            conn,
            "monitor_schedules",
            "cron_expression",
            "cron_expression TEXT",
        )
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")


def _trim_crawl_logs(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "crawl_logs"):
        return
    conn.execute(
        """
        DELETE FROM crawl_logs
        WHERE id NOT IN (
            SELECT id FROM crawl_logs ORDER BY id DESC LIMIT ?
        );
        """,
        (CRAWL_LOG_KEEP,),
    )


def init_db(db_path: Optional[Path] = None) -> None:
    """Initialize database tables, FTS5 virtual tables, and triggers."""
    path = db_path if db_path is not None else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with get_db(path) as conn:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            sql_script = f.read()
        conn.executescript(sql_script)
        migrate_schema(conn)
        conn.execute("UPDATE urls SET status='QUEUED' WHERE status='FETCHING';")
        conn.execute("UPDATE crawl_jobs SET status='PAUSED' WHERE status='RUNNING';")
        conn.execute("UPDATE research_tasks SET status='FAILED', error='进程在任务执行期间退出' WHERE status NOT IN ('COMPLETED', 'STOPPED', 'FAILED');")
        _trim_crawl_logs(conn)
