from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app import progress
from app.models import Activity, Athlete, Block, Goal, MacroPlan, SessionResult, TrainingSession
from app.strava import pack_streams

TODAY = date.today()
MONDAY = TODAY - timedelta(days=TODAY.weekday())


def act(id, athlete_id, day, km=8.0, secs=2880, efforts=None, streams=None):
    start = datetime.combine(day, datetime.min.time()).replace(hour=18)
    return Activity(
        id=id, athlete_id=athlete_id, name="Lauf", sport_type="Run",
        start_date=start.replace(tzinfo=UTC), start_date_local=start,
        distance_m=km * 1000, moving_time_s=secs, best_efforts=efforts,
        streams=pack_streams(streams) if streams else None, details_fetched=True,
    )


def test_riegel():
    # 10 km in 60:00 -> HM ≈ 2:12:23
    assert round(progress.riegel(3600, 10000, 21097.5)) == 7943


@pytest.fixture
def data(engine):
    with Session(engine) as s:
        g = s.scalars(select(Goal)).one()
        g.distance_m, g.target_time_s = 10000, 3600
        a = s.get(Athlete, 1)
        a.hr_zone_bounds = [130, 150, 165, 178]
        t = list(range(0, 1800, 5))
        z2 = {"time": t, "heartrate": [140] * len(t), "velocity_smooth": [2.5] * len(t), "moving": [True] * len(t)}
        s.add(act(1, 1, MONDAY - timedelta(weeks=3), efforts=[{"name": "5K", "elapsed_time": 1800}, {"name": "1K", "elapsed_time": 240}], streams=z2))
        s.add(act(2, 1, MONDAY - timedelta(weeks=1), efforts=[{"name": "5K", "elapsed_time": 1740}], streams=z2))
        s.add(act(3, 1, MONDAY - timedelta(weeks=20), efforts=[{"name": "5K", "elapsed_time": 1500}]))  # alt: fällt aus dem Fenster
        # Testlauf, gewertet über die ganze Aktivität
        s.add(act(4, 1, MONDAY, km=5.0, secs=1650))
        s.add(MacroPlan(id=1, goal_id=g.id, created_at=datetime.now(UTC), model="t", summary=""))
        s.flush()
        s.add(Block(id=1, macro_plan_id=1, idx=0, name="B", start_date=MONDAY - timedelta(days=7), end_date=MONDAY + timedelta(days=7), focus="", status="active"))
        s.flush()
        s.add(TrainingSession(id=1, block_id=1, date=MONDAY, kind="test", title="5-km-Test", is_test=True, steps=[]))
        s.flush()
        s.add(SessionResult(session_id=1, athlete_id=1, activity_id=4, status="done"))
        s.commit()
    return engine


def test_progress_trend_tests_and_zone_pace(data):
    with Session(data) as s:
        out = progress.progress(s, TODAY)
    assert out["goal"]["distance_m"] == 10000 and len(out["weeks"]) == 26
    f = out["athletes"][0]
    assert [t["basis"] for t in f["tests"]] == ["Test 5,0 km in 27:30"]
    trend = {w["week_start"]: w for w in f["trend"]}
    # Woche -3: nur 5 km in 30:00 -> 10 km ≈ 62:33
    assert trend[MONDAY - timedelta(weeks=3)]["predicted_s"] == round(progress.riegel(1800, 5000, 10000))
    # aktuelle Woche: Test (27:30) ist das Beste der letzten 8 Wochen
    assert trend[MONDAY]["predicted_s"] == round(progress.riegel(1650, 5000, 10000))
    assert trend[MONDAY]["basis"].startswith("Test")
    # 20 Wochen alte Bestzeit wirkt nur in ihrem 8-Wochen-Fenster
    assert all(w["predicted_s"] > 3000 for w in f["trend"] if w["week_start"] >= MONDAY - timedelta(weeks=4))
    z2 = f["zone_pace"][2]
    assert [p["week_start"] for p in z2] == [MONDAY - timedelta(weeks=3), MONDAY - timedelta(weeks=1)]
    assert z2[0]["pace_s_km"] == 400 and z2[0]["minutes"] == 20  # 2.5 m/s, 30 min - 10 min Aufwärmen
    assert f["zone_pace"][3] == []
    h = out["athletes"][1]
    assert h["trend"] == [] and h["zone_pace"][2] == []


def test_progress_api(client, data):
    r = client.get("/api/progress").json()
    assert r["athletes"][0]["tests"][0]["source"] == "test"
