from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app import results
from app.models import (
    Activity,
    Athlete,
    Block,
    MacroPlan,
    Preferences,
    SessionResult,
    SessionTarget,
    TrainingSession,
)
from app.strava import pack_streams

BOUNDS = [130, 150, 165, 178]
TODAY = date.today()


def streams(hr: list[int], speed: float = 2.78, step: int = 10) -> dict:
    t = [i * step for i in range(len(hr))]
    return {"time": t, "heartrate": hr, "velocity_smooth": [speed] * len(hr), "moving": [True] * len(hr)}


def run(id: int, athlete_id: int, day: date, hour: int = 18, km: float = 8.0, hr=None, speed=2.78) -> Activity:
    start = datetime.combine(day, datetime.min.time()).replace(hour=hour)
    return Activity(
        id=id,
        athlete_id=athlete_id,
        name=f"Lauf {id}",
        sport_type="Run",
        start_date=start.replace(tzinfo=UTC),
        start_date_local=start,
        distance_m=km * 1000,
        moving_time_s=int(km * 1000 / speed),
        average_hr=140,
        streams=pack_streams(streams(hr or [140] * 300, speed)),
        details_fetched=True,
    )


def sess(**kw) -> TrainingSession:
    base = dict(block_id=1, kind="easy", title="Locker", distance_km=8.0, hr_zone=2, steps=[])
    return TrainingSession(**(base | kw))


PREFS = Preferences(id=1, zone_time_threshold_pct=80, distance_threshold_pct=90)


def athlete() -> Athlete:
    return Athlete(id=1, slug="f", name="F", hr_zone_bounds=BOUNDS)


# --- Bewertung --------------------------------------------------------------


def test_easy_run_below_zone_counts_and_above_does_not():
    x = sess(date=TODAY)
    a = run(1, 1, TODAY)
    # 75 % in Z1/Z2, 25 % darüber -> unter 80 % -> teilweise
    st = streams([125] * 150 + [145] * 75 + [160] * 75)
    ev = results.evaluate(x, athlete(), a, st, None, PREFS)
    assert ev["quality_pct"] == 75 and ev["volume_pct"] == 100 and ev["status"] == "partial"
    ev = results.evaluate(x, athlete(), a, streams([140] * 300), None, PREFS)
    assert ev["status"] == "done" and ev["quality_label"] == "Zeit bis Z2"


def test_short_run_is_partial():
    ev = results.evaluate(sess(date=TODAY), athlete(), run(1, 1, TODAY, km=6.0), streams([140] * 300), None, PREFS)
    assert ev["volume_pct"] == 75 and ev["status"] == "partial"


def test_duration_based_volume_and_missing_hr():
    x = sess(date=TODAY, distance_km=None, duration_min=40)
    a = run(1, 1, TODAY, km=7.0)  # 7 km bei 2.78 m/s ≈ 42 min
    ev = results.evaluate(x, athlete(), a, None, None, PREFS)
    assert ev["volume_pct"] == 105 and ev["quality_pct"] is None and ev["status"] == "done"


def test_intervals_with_pace_window():
    steps = [
        {"label": "Ein", "duration_min": 15, "distance_km": None, "hr_zone": 2},
        {"label": "4x4 min", "duration_min": 16, "distance_km": None, "hr_zone": 4},
    ]
    x = sess(date=TODAY, kind="intervals", hr_zone=4, steps=steps, distance_km=None, duration_min=45)
    target = SessionTarget(session_id=1, athlete_id=1, pace_min_s_km=300, pace_max_s_km=310)  # 5:00-5:10
    # 16 min = 960 s, davon 800 s im Fenster (3.3 m/s ≈ 5:03 /km)
    st = streams([150] * 80, speed=3.3)
    st["time"] = [i * 10 for i in range(80)]
    ev = results.evaluate(x, athlete(), run(1, 1, TODAY, km=8.0), st, target, PREFS)
    assert ev["quality_label"] == "Belastung im Pace-Fenster"
    assert ev["quality_pct"] == round(790 / 960 * 100)


def test_intervals_without_pace_use_hr():
    steps = [{"label": "3x8", "duration_min": 24, "distance_km": None, "hr_zone": 3}]
    x = sess(date=TODAY, kind="tempo", hr_zone=3, steps=steps, distance_km=None, duration_min=50)
    st = streams([155] * 150 + [140] * 150)  # 1490 s ab Z3 (>150)
    ev = results.evaluate(x, athlete(), run(1, 1, TODAY), st, None, PREFS)
    assert ev["quality_label"] == "Belastung ab Z3" and ev["quality_pct"] == 100


def test_test_run_only_checks_completion():
    ev = results.evaluate(sess(date=TODAY, kind="test", distance_km=None, duration_min=None), athlete(), run(1, 1, TODAY), None, None, PREFS)
    assert ev == {"status": "done", "volume_pct": None, "quality_pct": None, "quality_label": None}


# --- Zuordnung --------------------------------------------------------------


def test_auto_match_same_day_by_closest_distance():
    short, long = sess(id=1, date=TODAY, distance_km=4.0), sess(id=2, date=TODAY, distance_km=12.0)
    r_short, r_long = run(10, 1, TODAY, hour=19, km=4.2), run(11, 1, TODAY, hour=7, km=11.5)
    other_day = run(12, 1, TODAY - timedelta(days=1))
    m = results.auto_match([short, long], [r_short, other_day, r_long])
    assert m[1].id == 10 and m[2].id == 11
    # mehr Läufe als Einheiten: der kürzere bleibt Extra
    m = results.auto_match([long], [r_short, r_long])
    assert m == {2: r_long}


@pytest.fixture
def plan(engine):
    """Aktiver Block mit gemeinsamen Einheiten vorgestern/gestern/morgen und einer Solo-Einheit."""
    with Session(engine) as s:
        for a in s.scalars(select(Athlete)).all():
            a.hr_zone_bounds = BOUNDS
        s.add(MacroPlan(id=1, goal_id=1, created_at=datetime.now(UTC), model="t", summary=""))
        s.flush()
        s.add(Block(id=1, macro_plan_id=1, idx=0, name="B1", start_date=TODAY - timedelta(days=7), end_date=TODAY + timedelta(days=7), focus="", status="active"))
        s.flush()
        s.add(sess(id=1, date=TODAY - timedelta(days=2)))
        s.add(sess(id=2, date=TODAY - timedelta(days=1)))
        s.add(sess(id=3, date=TODAY + timedelta(days=1)))
        s.add(sess(id=4, date=TODAY - timedelta(days=1), athlete_id=1, title="Solo", distance_km=5.0))
        s.add(run(100, 1, TODAY - timedelta(days=2)))
        s.add(run(101, 1, TODAY - timedelta(days=1), hour=7, km=5))
        s.add(run(102, 2, TODAY - timedelta(days=2), km=6))
        s.add(run(103, 2, TODAY - timedelta(days=3), km=4))  # Extra
        s.commit()
    return engine


def test_recompute_matches_and_derives_missed(plan):
    with Session(plan) as s:
        results.recompute(s, TODAY)
        rows = {(r.session_id, r.athlete_id): r for r in s.scalars(select(SessionResult)).all()}
        assert rows[(1, 1)].activity_id == 100 and rows[(1, 1)].status == "done"
        assert rows[(1, 2)].activity_id == 102 and rows[(1, 2)].status == "partial"  # 6 von 8 km
        assert rows[(4, 1)].activity_id == 101  # Solo-Einheit morgens
        assert (2, 1) not in rows  # Abendlauf fehlt
        x2 = s.get(TrainingSession, 2)
        assert results.status_for(x2, None, TODAY) == "missed"
        assert results.status_for(s.get(TrainingSession, 3), None, TODAY) == "planned"


def test_manual_skip_and_reassign_survive_recompute(plan):
    with Session(plan) as s:
        results.set_manual(s, 2, 2, None, skipped=True)  # Hannah krank
        results.set_manual(s, 2, 1, 101, skipped=False)  # Frederiks Morgenlauf gehört zur Abendeinheit
        results.recompute(s, TODAY)
        rows = {(r.session_id, r.athlete_id): r for r in s.scalars(select(SessionResult)).all()}
        assert rows[(2, 2)].status == "skipped" and rows[(2, 2)].manual
        assert rows[(2, 1)].activity_id == 101 and rows[(2, 1)].status == "partial"
        assert (4, 1) not in rows  # Lauf 101 ist vergeben, Solo-Einheit damit offen
        results.reset_manual(s, 2, 1)
        rows = {(r.session_id, r.athlete_id): r for r in s.scalars(select(SessionResult)).all()}
        assert rows[(4, 1)].activity_id == 101


def test_draft_blocks_are_not_evaluated(plan):
    with Session(plan) as s:
        s.get(Block, 1).status = "draft"
        s.commit()
        results.recompute(s, TODAY)
        assert s.scalars(select(SessionResult)).all() == []


# --- API --------------------------------------------------------------------


def test_plan_api_contains_results_and_stats(client, plan):
    with Session(plan) as s:
        results.recompute(s, TODAY)
    b = client.get("/api/plan").json()["blocks"][0]
    by_id = {x["id"]: x for x in b["sessions"]}
    f = next(t for t in by_id[1]["targets"] if t["athlete_id"] == 1)
    assert f["result"]["status"] == "done" and f["result"]["distance_km"] == 8.0
    stats = {x["athlete_id"]: x for x in b["stats"]}
    assert stats[1] == {"athlete_id": 1, "due": 3, "done": 2, "partial": 0, "missed": 1, "skipped": 0}
    assert stats[2]["partial"] == 1 and stats[2]["missed"] == 1


def test_manual_result_api(client, plan):
    assert client.put("/api/plan/sessions/2/results/2", json={"skipped": True}).status_code == 200
    # fremde Aktivität und fremde Solo-Einheit werden abgelehnt
    assert client.put("/api/plan/sessions/2/results/2", json={"activity_id": 100}).status_code == 400
    assert client.put("/api/plan/sessions/4/results/2", json={"skipped": True}).status_code == 400
    cands = client.get("/api/plan/sessions/2/candidates/1").json()
    assert [c["id"] for c in cands] == [100, 101]
    assert client.delete("/api/plan/sessions/2/results/2").status_code == 200


def test_week_summary_and_activity_titles(client, plan):
    with Session(plan) as s:
        results.recompute(s, TODAY)
    weeks = {w["athlete_id"]: w for w in client.get("/api/plan/week", params={"day": (TODAY - timedelta(days=1)).isoformat()}).json()}
    assert weeks[2]["extra_km"] in (4.0, 0.0)  # Extra-Lauf kann in der Vorwoche liegen
    acts = {a["id"]: a for a in client.get("/api/activities", params={"athlete_id": 2}).json()}
    assert acts[102]["session_title"] == "Locker" and acts[103]["session_title"] is None


def test_move_session_within_block(client, plan):
    with Session(plan) as s:
        results.recompute(s, TODAY)
    # Einheit 2 (gestern, verpasst) auf vorgestern schieben: dort liegt nur Lauf 100 (8 km),
    # der jetzt der längeren Einheit zugeordnet wird
    r = client.patch("/api/plan/sessions/3", json={"date": (TODAY - timedelta(days=3)).isoformat()})
    assert r.status_code == 200
    b = client.get("/api/plan").json()["blocks"][0]
    moved = next(x for x in b["sessions"] if x["id"] == 3)
    h = next(t for t in moved["targets"] if t["athlete_id"] == 2)
    assert h["result"]["activity_id"] == 103  # Hannahs Lauf vom Tag zuvor passt jetzt
    out = client.patch("/api/plan/sessions/3", json={"date": (TODAY + timedelta(days=30)).isoformat()})
    assert out.status_code == 400 and "innerhalb des Blocks" in out.json()["detail"]
