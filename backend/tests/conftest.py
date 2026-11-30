import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session

from app.api import calendar as calendar_api
from app.api import plan as plan_api
from app.api import strava as strava_api
from app.config import settings
from app.db import get_session, init_db, make_engine
from app.main import app
from app.seed import seed


@pytest.fixture(autouse=True)
def strava_credentials(monkeypatch):
    monkeypatch.setattr(settings, "strava_frederik_client_id", "cid")
    monkeypatch.setattr(settings, "strava_frederik_client_secret", "secret")


@pytest.fixture
def engine():
    eng = make_engine("sqlite://", poolclass=StaticPool)
    init_db(eng)
    seed(eng)
    return eng


@pytest.fixture
def client(engine, monkeypatch):
    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    monkeypatch.setattr(strava_api, "engine", engine)
    monkeypatch.setattr(plan_api, "engine", engine)
    monkeypatch.setattr(calendar_api, "engine", engine)
    # Ohne "with": lifespan startet nicht und legt keine echte DB an
    yield TestClient(app)
    app.dependency_overrides.clear()
