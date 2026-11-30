import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session

from app.db import get_session, init_db, make_engine
from app.main import app
from app.seed import seed


@pytest.fixture
def client():
    eng = make_engine("sqlite://", poolclass=StaticPool)
    init_db(eng)
    seed(eng)

    def _session():
        with Session(eng) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    # Ohne "with": lifespan startet nicht und legt keine echte DB an
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_seeded_profiles_and_goal(client):
    names = [a["name"] for a in client.get("/api/athletes").json()]
    assert names == ["Frederik", "Hannah"]
    g = client.get("/api/goal").json()
    assert g["race_date"] == "2027-10-03" and g["target_time_s"] == 7800


def test_update_goal(client):
    body = {"name": "HM Köln", "race_date": "2027-10-03", "distance_m": 21097, "target_time_s": 7500}
    assert client.put("/api/goal", json=body).json()["target_time_s"] == 7500
    assert client.get("/api/goal").json()["target_time_s"] == 7500


def test_availability_replace_and_validation(client):
    slots = [
        {"weekday": 1, "time": "18:30"},
        {"weekday": 6, "time": "09:00", "is_long_run": True},
        {"weekday": 4, "time": "07:00", "athlete_id": 1},
    ]
    r = client.put("/api/availability", json=slots)
    assert r.status_code == 200 and len(r.json()) == 3
    assert client.put("/api/availability", json=[{"weekday": 1, "time": "25:00"}]).status_code == 422
    two_long = [{"weekday": 5, "time": "09:00", "is_long_run": True}] * 2
    assert client.put("/api/availability", json=two_long).status_code == 422


def test_athlete_zones_validation(client):
    ok = client.patch("/api/athletes/1", json={"hr_zone_bounds": [130, 145, 160, 175]})
    assert ok.status_code == 200
    bad = client.patch("/api/athletes/1", json={"hr_zone_bounds": [150, 140, 160, 175]})
    assert bad.status_code == 422
    r = client.patch("/api/athletes/2", json={"constraints_text": "Knie > 15 km"})
    assert r.json()["constraints_text"] == "Knie > 15 km"
