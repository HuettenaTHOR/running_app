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


# Spalten, die aus bestehenden Datenbanken entfernt werden (SQLite >= 3.35)
DROPPED_COLUMNS = [("availabilityslot", "time"), ("trainingsession", "time")]


def _migrate(eng: Engine) -> None:
    with eng.begin() as conn:
        for table, column in DROPPED_COLUMNS:
            cols = [row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")]
            if column in cols:
                conn.exec_driver_sql(f"ALTER TABLE {table} DROP COLUMN {column}")


def init_db(eng: Engine = engine) -> None:
    from . import models  # noqa: F401  registriert die Tabellen

    SQLModel.metadata.create_all(eng)
    _migrate(eng)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
