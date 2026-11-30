import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlmodel import Session

from app import strava
from app.analysis import zone_seconds
from app.api import strava as strava_api
from app.main import app
from app.models import Activity, Athlete, StravaSync, StravaToken

RUN = {
    "id": 101,
    "name": "Lockerer Lauf",
    "sport_type": "Run",
    "start_date": "2026-11-20T17:30:00Z",
    "start_date_local": "2026-11-20T18:30:00Z",
    "distance": 8000.0,
    "moving_time": 2880,
    "elapsed_time": 2950,
    "total_elevation_gain": 40.0,
    "has_heartrate": True,
    "average_heartrate": 141.0,
    "max_heartrate": 158.0,
}
RIDE = {
    **RUN,
    "id": 102,
    "name": "Rolle",
    "sport_type": "VirtualRide",
    "start_date": "2026-11-21T17:30:00Z",
    "start_date_local": "2026-11-21T18:30:00Z",
}
STREAMS = {
    "time": {"data": [0, 10, 20, 30, 40]},
    "heartrate": {"data": [120, 128, 140, 150, 150]},
    "moving": {"data": [True, True, True, True, False]},
}


class FakeStrava:
    """Simuliert die Strava-API und protokolliert Aufrufe."""

    def __init__(self, activities=None, status=200):
        self.activities = activities if activities is not None else [RUN, RIDE]
        self.status = status
        self.calls: list[httpx.Request] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        path = req.url.path
        if path == "/oauth/token":
            return httpx.Response(
                200,
                json={"access_token": "new-at", "refresh_token": "new-rt", "expires_at": int(time.time()) + 21600, "athlete": {"id": 777}},
            )
        if self.status != 200:
            return httpx.Response(self.status)
        if path == "/api/v3/athlete/activities":
            return httpx.Response(200, json=self.activities if req.url.params["page"] == "1" else [])
        if path == "/api/v3/athlete/zones":
            zones = [{"min": 0, "max": 125}, {"min": 125, "max": 145}, {"min": 145, "max": 160}, {"min": 160, "max": 172}, {"min": 172, "max": -1}]
            return httpx.Response(200, json={"heart_rate": {"custom_zones": False, "zones": zones}})
        if path.endswith("/streams"):
            return httpx.Response(200, json=STREAMS)
        if path.startswith("/api/v3/activities/"):
            return httpx.Response(200, json={"best_efforts": [{"name": "5k", "distance": 5000, "elapsed_time": 1750, "x": 1}]})
        return httpx.Response(404)

    def factory(self, budget=strava.REQUEST_BUDGET):
        return lambda: strava.StravaClient(httpx.Client(transport=httpx.MockTransport(self.handler)), budget)


def _connect(engine, expires_at=0):
    with Session(engine) as s:
        s.add(StravaToken(athlete_id=1, access_token="old-at", refresh_token="old-rt", expires_at=expires_at))
        s.commit()


def test_zone_seconds_counts_moving_time_per_zone():
    streams = {k: v["data"] for k, v in STREAMS.items()}
    # Grenzen Z1..Z4: 125/145/160/172 -> 128,140 in Z2; 150 in Z3; letzter Punkt steht
    assert zone_seconds(streams, [125, 145, 160, 172]) == [0, 20, 10, 0, 0]
    assert zone_seconds(streams, None) is None
    assert zone_seconds({"time": [0, 1]}, [1, 2, 3, 4]) is None


def test_zone_bounds_from_strava():
    zones = {"heart_rate": {"zones": [{"max": 120}, {"max": 140}, {"max": 155}, {"max": 170}, {"max": -1}]}}
    assert strava.zone_bounds_from_strava(zones) == [120, 140, 155, 170]
    assert strava.zone_bounds_from_strava({}) is None


def test_sync_refreshes_token_and_stores_activities(engine):
    _connect(engine, expires_at=0)
    fake = FakeStrava()
    assert strava.sync_all(engine, fake.factory())

    with Session(engine) as s:
        tok = s.get(StravaToken, 1)
        assert (tok.access_token, tok.refresh_token) == ("new-at", "new-rt")
        run, ride = s.get(Activity, 101), s.get(Activity, 102)
        assert run.details_fetched and run.best_efforts == [{"name": "5k", "distance": 5000, "elapsed_time": 1750}]
        assert strava.unpack_streams(run.streams)["heartrate"] == [120, 128, 140, 150, 150]
        assert run.start_date_local.hour == 18
        # Andere Sportarten: nur Zusammenfassung, keine Detail-Requests
        assert ride.details_fetched and ride.streams is None
        assert s.get(StravaSync, 1).last_error is None

    detail_calls = [c for c in fake.calls if c.url.path.startswith("/api/v3/activities/")]
    assert len(detail_calls) == 2  # Detail + Streams nur für den Lauf


def test_second_sync_only_fetches_newer_activities(engine):
    _connect(engine, expires_at=int(time.time()) + 3600)
    strava.sync_all(engine, FakeStrava().factory())
    fake = FakeStrava(activities=[])
    strava.sync_all(engine, fake.factory())
    listing = next(c for c in fake.calls if c.url.path == "/api/v3/athlete/activities")
    # after = Startzeit des neuesten Eintrags (RIDE, 2026-11-21T17:30Z)
    assert listing.url.params["after"] == "1795282200"
    assert not any(c.url.path == "/oauth/token" for c in fake.calls)


def test_budget_exhausted_keeps_pending_details(engine):
    _connect(engine, expires_at=int(time.time()) + 3600)
    strava.sync_all(engine, FakeStrava().factory(budget=2))  # Liste + 1 Request
    with Session(engine) as s:
        assert s.get(Activity, 101).details_fetched is False
        assert s.get(StravaSync, 1).last_error is None  # sauber abgebrochen, wird später fortgesetzt


def test_rate_limit_is_recorded(engine):
    _connect(engine, expires_at=int(time.time()) + 3600)
    strava.sync_all(engine, FakeStrava(status=429).factory())
    with Session(engine) as s:
        assert "Rate-Limit" in s.get(StravaSync, 1).last_error


def test_connect_redirects_to_strava(client):
    r = client.get("/api/strava/frederik/connect", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["client_id"] == ["cid"] and q["state"] == ["frederik"]
    assert "activity:read_all" in q["scope"][0]
    assert q["redirect_uri"][0].endswith("/api/strava/callback")
    # Hannah ohne eigene App nutzt Frederiks App
    r = client.get("/api/strava/hannah/connect", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["client_id"] == ["cid"] and q["state"] == ["hannah"]


def test_no_strava_app_at_all(client, monkeypatch):
    monkeypatch.setattr(strava.settings, "strava_frederik_client_id", "")
    assert client.get("/api/strava/hannah/connect", follow_redirects=False).status_code == 400


def test_own_app_takes_precedence(monkeypatch):
    monkeypatch.setattr(strava.settings, "strava_hannah_client_id", "hid")
    monkeypatch.setattr(strava.settings, "strava_hannah_client_secret", "hsecret")
    assert strava.settings.strava_credentials("hannah") == ("hid", "hsecret")
    assert strava.settings.strava_credentials("frederik") == ("cid", "secret")


def test_shared_app_shares_request_budget(engine):
    with Session(engine) as s:
        for athlete_id in (1, 2):
            s.add(StravaToken(athlete_id=athlete_id, access_token="at", refresh_token="rt", expires_at=int(time.time()) + 3600))
        s.commit()
    fake = FakeStrava()
    created = []

    def factory():
        c = fake.factory()()
        created.append(c)
        return c

    strava.sync_all(engine, factory)
    assert len(created) == 1  # beide Profile über dieselbe App -> ein Budget
    assert created[0].used == len(fake.calls)


@pytest.fixture
def fake_api():
    fake = FakeStrava()
    app.dependency_overrides[strava_api.get_client_factory] = lambda: fake.factory()
    yield fake
    app.dependency_overrides.pop(strava_api.get_client_factory, None)


def test_callback_stores_token_zones_and_syncs(client, engine, fake_api):
    r = client.get(
        "/api/strava/callback",
        params={"state": "frederik", "code": "abc", "scope": "read,activity:read_all,profile:read_all"},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/#/einstellungen?strava=ok"
    with Session(engine) as s:
        a = s.get(Athlete, 1)
        assert a.strava_athlete_id == 777 and a.hr_zone_bounds == [125, 145, 160, 172]
        assert s.get(Activity, 101) is not None  # Hintergrund-Sync lief

    status = {x["athlete_id"]: x for x in client.get("/api/strava/status").json()}
    assert status[1]["connected"] and status[1]["activities"] == 2 and status[1]["pending_details"] == 0
    assert not status[2]["connected"] and status[2]["configured"]  # über Frederiks App

    acts = client.get("/api/activities", params={"athlete_id": 1}).json()
    assert [a["id"] for a in acts] == [102, 101]
    run = acts[1]
    assert run["is_run"] and run["zone_seconds"] == [0, 20, 10, 0, 0]


def test_callback_without_activity_scope(client, fake_api):
    r = client.get(
        "/api/strava/callback", params={"state": "frederik", "code": "abc", "scope": "read"}, follow_redirects=False
    )
    assert r.headers["location"].endswith("strava=rechte")


def test_missing_credentials_is_reported(engine, monkeypatch):
    _connect(engine, expires_at=0)
    monkeypatch.setattr(strava.settings, "strava_frederik_client_secret", "")
    strava.sync_all(engine, FakeStrava().factory())
    with Session(engine) as s:
        assert "Zugangsdaten" in s.get(StravaSync, 1).last_error
