from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from .config import settings


def make_engine(url: str, **kwargs) -> Engine:
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False}, **kwargs)

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return engine


engine = make_engine(settings.database_url)


# Schemaänderungen an bestehenden Tabellen (create_all legt nur neue Tabellen an)
DROPPED_COLUMNS = [("availabilityslot", "time"), ("trainingsession", "time")]
ADDED_COLUMNS = [
    ("trainingsession", "gcal_event_id", "VARCHAR"),
    ("trainingsession", "gcal_hash", "VARCHAR"),
    ("trainingsession", "gcal_date", "DATE"),
    ("trainingsession", "gcal_removed", "BOOLEAN NOT NULL DEFAULT 0"),
]


def _migrate(eng: Engine) -> None:
    with eng.begin() as conn:

        def columns(table: str) -> list[str]:
            return [row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")]

        for table, column in DROPPED_COLUMNS:
            if column in columns(table):
                conn.exec_driver_sql(f"ALTER TABLE {table} DROP COLUMN {column}")
        for table, column, ddl in ADDED_COLUMNS:
            if column not in columns(table):
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_db(eng: Engine = engine) -> None:
    from . import models  # noqa: F401  registriert die Tabellen

    SQLModel.metadata.create_all(eng)
    _migrate(eng)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
