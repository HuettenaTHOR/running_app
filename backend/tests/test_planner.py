import time
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app import planner
from app.analysis import athlete_summary, hr_range, weighted_median, zone_speed_samples
from app.api import plan as plan_api
from app.main import app
from app.models import Activity, Athlete, AvailabilitySlot, Block, Goal, MacroPlan, SessionTarget, TrainingSession
from app.strava import pack_streams

TODAY = date(2026, 11, 30)  # Montag
RACE = date(2027, 10, 3)


def macro_out(start=TODAY, n=7, **over):
    blocks = [
        planner.MacroBlockOut(
            name=f"Block {i + 1}",
            # absichtlich unsaubere Grenzen: werden normalisiert
            start_date=start + timedelta(weeks=6 * i, days=1),
            end_date=start + timedelta(weeks=6 * (i + 1), days=-1),
            focus="Grundlage",
            objectives=["Langer Lauf 12 km in Z2"],
            weekly_km_start=20,
            weekly_km_end=26,
        )
        for i in range(n)
    ]
    return planner.MacroPlanOut(summary="Aufbau in sieben Blöcken.", **({"blocks": blocks} | over))


def session_out(d: date, **over):
    base = dict(
        date=d,
        time="18:30",
        kind="easy",
        title="Locker",
        description="Grundlage.",
        distance_km=8.0,
        duration_min=50,
        hr_zone=2,
        steps=[planner.StepOut(label="Locker", duration_min=50, distance_km=None, hr_zone=2)],
        is_test=False,
        solo_athlete=None,
        targets=[],
    )
    return planner.SessionOut(**(base | over))


def block_out(start: date, sessions=None):
    sessions = sessions or [
        session_out(start + timedelta(days=1)),
        session_out(
            start + timedelta(days=3),
            kind="intervals",
            title="5x1000",
            hr_zone=4,
            targets=[
                planner.TargetOut(athlete="frederik", pace_fast="5:05", pace_slow="5:15", note=""),
                planner.TargetOut(athlete="hannah", pace_fast="5:20", pace_slow="5:30", note="erste Wdh. ruhig"),
            ],
        ),
        session_out(start + timedelta(days=4), time="07:00", title="Solo locker", solo_athlete="frederik"),
    ]
    return planner.BlockPlanOut(notes="Ruhiger Einstieg.", sessions=sessions)


class FakeLLM:
    def __init__(self, block_sessions=None):
        self.calls = []
        self.block_sessions = block_sessions

    def __call__(self, system, user, output):
        self.calls.append((output, user))
        if output is planner.MacroPlanOut:
            start = date.fromisoformat(user.split("Makroplan vom ")[1][:10])
            return macro_out(start, n=(RACE - start).days // 42), "claude-test"
        start = date.fromisoformat(user.split("vom ")[-1].split(" bis")[0])
        return block_out(start, self.block_sessions), "claude-test"


@pytest.fixture(autouse=True)
def goal(engine):
    with Session(engine) as s:
        g = s.scalars(select(Goal)).one()
        g.race_date, g.distance_m, g.target_time_s = RACE, 21097, 7800
        s.commit()


@pytest.fixture
def slots(engine):
    with Session(engine) as s:
        s.add(AvailabilitySlot(weekday=1, time="18:30"))
        s.add(AvailabilitySlot(weekday=3, time="18:30"))
        s.add(AvailabilitySlot(weekday=6, time="09:00", is_long_run=True))
        s.add(AvailabilitySlot(weekday=4, time="07:00", athlete_id=1))
        s.commit()


# --- Analyse ----------------------------------------------------------------


def test_hr_range():
    b = [130, 150, 165, 178]
    assert hr_range(1, b) == (None, 130)
    assert hr_range(2, b) == (131, 150)
    assert hr_range(5, b) == (179, None)
    assert hr_range(2, None) is None


def test_zone_speed_samples_skip_warmup_and_median():
    t = list(range(0, 1200, 10))
    streams = {"time": t, "heartrate": [140] * len(t), "velocity_smooth": [3.0] * len(t), "moving": [True] * len(t)}
    samples = zone_speed_samples(streams, [130, 150, 165, 178], 2)
    assert sum(w for _, w in samples) == 1190 - 600 + 0  # nur t > 600
    assert weighted_median([(3.0, 10), (2.0, 1), (4.0, 1)]) == 3.0


def test_athlete_summary(engine):
    with Session(engine) as s:
        a = s.get(Athlete, 1)
        a.hr_zone_bounds = [130, 150, 165, 178]
        t = list(range(0, 1800, 5))
        for i, d in enumerate([TODAY - timedelta(days=8), TODAY - timedelta(days=3)]):
            s.add(
                Activity(
                    id=i + 1,
                    athlete_id=1,
                    name="Lauf",
                    sport_type="Run",
                    start_date=datetime.combine(d, datetime.min.time(), UTC),
                    start_date_local=datetime.combine(d, datetime.min.time()),
                    distance_m=8000,
                    moving_time_s=2880,
                    best_efforts=[{"name": "5K", "distance": 5000, "elapsed_time": 1700 - i * 50}],
                    streams=pack_streams({"time": t, "heartrate": [140] * len(t), "velocity_smooth": [2.78] * len(t)}),
                    details_fetched=True,
                )
            )
        s.add(
            Activity(
                id=3, athlete_id=1, name="Rolle", sport_type="VirtualRide",
                start_date=datetime(2026, 11, 26, tzinfo=UTC), start_date_local=datetime(2026, 11, 26),
                moving_time_s=3600, details_fetched=True,
            )
        )
        s.commit()
        out = athlete_summary(s, a, TODAY)
    assert out["has_strava_data"] and len(out["weekly"]) == 26
    assert out["weekly"][-2]["run_km"] == 8.0 and out["weekly"][-2]["other_hours"] == {"VirtualRide": 1.0}
    assert out["best_efforts_6_months"]["5 km"].startswith("27:30")
    assert out["pace_in_z2_by_month"][0]["pace_min_km"] == "6:00"
    assert out["last_runs"][-1]["zone_pct"] == [0, 100, 0, 0, 0]


# --- Planung ----------------------------------------------------------------


def test_macro_requires_shared_slots(engine):
    with Session(engine) as s, pytest.raises(planner.PlanningError, match="Trainingszeiten"):
        planner.generate_macro(s, TODAY, llm=FakeLLM())


def test_macro_blocks_are_contiguous_until_race(engine, slots):
    with Session(engine) as s:
        macro = planner.generate_macro(s, TODAY, llm=FakeLLM())
        blocks = s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all()
    assert blocks[0].start_date == TODAY
    assert blocks[-1].end_date == RACE
    for a, b in zip(blocks, blocks[1:]):
        assert b.start_date == a.end_date + timedelta(days=1)
    assert all(b.status == "planned" for b in blocks)


def test_new_macro_supersedes_old(engine, slots):
    with Session(engine) as s:
        first = planner.generate_macro(s, TODAY, llm=FakeLLM())
        planner.generate_macro(s, TODAY, llm=FakeLLM())
        s.refresh(first)
        assert not first.is_current
        assert len(s.scalars(select(MacroPlan).where(MacroPlan.is_current)).all()) == 1


def test_generate_block_stores_sessions_and_targets(engine, slots):
    llm = FakeLLM()
    with Session(engine) as s:
        macro = planner.generate_macro(s, TODAY, llm=llm)
        b0 = s.scalars(select(Block).where(Block.macro_plan_id == macro.id, Block.idx == 0)).one()
        planner.generate_block(s, b0.id, TODAY, feedback="weniger Intervalle", llm=llm)
        s.refresh(b0)
        sessions = s.scalars(select(TrainingSession).where(TrainingSession.block_id == b0.id)).all()
        targets = s.scalars(select(SessionTarget)).all()
    assert b0.status == "draft" and b0.plan_notes == "Ruhiger Einstieg."
    assert [x.title for x in sessions] == ["Locker", "5x1000", "Solo locker"]
    assert sessions[2].athlete_id == 1
    assert {(t.athlete_id, t.pace_min_s_km, t.pace_max_s_km) for t in targets} == {(1, 305, 315), (2, 320, 330)}
    prompt = llm.calls[-1][1]
    assert "weniger Intervalle" in prompt and '"who": "frederik"' in prompt


def test_generate_block_rejects_dates_outside_block(engine, slots):
    llm = FakeLLM(block_sessions=[session_out(TODAY - timedelta(days=1))])
    with Session(engine) as s:
        macro = planner.generate_macro(s, TODAY, llm=llm)
        b0 = s.scalars(select(Block).where(Block.macro_plan_id == macro.id, Block.idx == 0)).one()
        with pytest.raises(planner.PlanningError, match="außerhalb"):
            planner.generate_block(s, b0.id, TODAY, llm=llm)


def test_regenerating_block_replaces_sessions(engine, slots):
    llm = FakeLLM()
    with Session(engine) as s:
        macro = planner.generate_macro(s, TODAY, llm=llm)
        b0 = s.scalars(select(Block).where(Block.macro_plan_id == macro.id, Block.idx == 0)).one()
        planner.generate_block(s, b0.id, TODAY, llm=llm)
        planner.generate_block(s, b0.id, TODAY, llm=llm)
        assert len(s.scalars(select(TrainingSession)).all()) == 3
        assert len(s.scalars(select(SessionTarget)).all()) == 2


def test_next_block_due(engine, slots):
    with Session(engine) as s:
        macro = planner.generate_macro(s, TODAY, llm=FakeLLM())
        blocks = s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all()
        blocks[0].status = "active"
        s.commit()
        assert planner.next_block_due(s, blocks[0].end_date - timedelta(days=4)) is None
        assert planner.next_block_due(s, blocks[0].end_date - timedelta(days=3)).id == blocks[1].id


# --- API --------------------------------------------------------------------


def _wait_for_job():
    for _ in range(100):
        if not planner.job.running:
            return
        time.sleep(0.05)
    raise AssertionError("Job läuft noch")


def test_plan_api_flow(client, engine, slots):
    with Session(engine) as s:
        s.get(Athlete, 1).hr_zone_bounds = [130, 150, 165, 178]
        s.commit()
    app.dependency_overrides[plan_api.get_llm] = lambda: FakeLLM()
    try:
        assert client.get("/api/plan").json()["macro"] is None
        r = client.post("/api/plan/macro", json={"feedback": None})
        assert r.status_code == 200
        _wait_for_job()
        plan = client.get("/api/plan").json()
        assert plan["job"]["error"] is None
        b0 = plan["blocks"][0]
        assert b0["status"] == "draft" and len(b0["sessions"]) == 3
        easy = b0["sessions"][0]
        # gemeinsame Einheit: Zielwerte für beide, HF-Bereich nur wo Zonen bekannt sind
        assert [(t["athlete_id"], t["hr_min"], t["hr_max"]) for t in easy["targets"]] == [(1, 131, 150), (2, None, None)]
        solo = b0["sessions"][2]
        assert [t["athlete_id"] for t in solo["targets"]] == [1]

        assert client.post(f"/api/plan/blocks/{b0['id']}/confirm").json()["status"] == "active"
        assert client.post(f"/api/plan/blocks/{b0['id']}/generate", json={}).status_code == 409
    finally:
        app.dependency_overrides.pop(plan_api.get_llm, None)


def test_plan_api_reports_errors(client):
    app.dependency_overrides[plan_api.get_llm] = lambda: FakeLLM()
    try:
        client.post("/api/plan/macro", json={})
        _wait_for_job()
        assert "Trainingszeiten" in client.get("/api/plan").json()["job"]["error"]
    finally:
        app.dependency_overrides.pop(plan_api.get_llm, None)


def test_new_macro_keeps_confirmed_blocks(engine, slots):
    llm = FakeLLM()
    with Session(engine) as s:
        first = planner.generate_macro(s, TODAY, llm=llm)
        b0 = s.scalars(select(Block).where(Block.macro_plan_id == first.id, Block.idx == 0)).one()
        planner.generate_block(s, b0.id, TODAY, llm=llm)
        b0.status = "active"
        s.commit()

        # Ziel wechselt (z. B. nach einer Überraschung), Plan wird neu erstellt
        macro = planner.generate_macro(s, TODAY + timedelta(days=10), llm=llm)
        blocks = s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all()
        assert blocks[0].id == b0.id and blocks[0].status == "active"
        assert len(s.scalars(select(TrainingSession).where(TrainingSession.block_id == b0.id)).all()) == 3
        assert blocks[1].start_date == b0.end_date + timedelta(days=1)
        assert [b.idx for b in blocks] == list(range(len(blocks)))
        assert blocks[-1].end_date == RACE
    assert "Bereits bestätigte Blöcke" in llm.calls[-1][1]


def test_macro_job_skips_block_planning_while_block_active(engine, slots):
    llm = FakeLLM()
    with Session(engine) as s:
        first = planner.generate_macro(s, TODAY, llm=llm)
        b0 = s.scalars(select(Block).where(Block.macro_plan_id == first.id, Block.idx == 0)).one()
        b0.status = "active"
        s.commit()
    planner.start_job("test", planner.macro_job(engine, None, llm), background=False)
    assert planner.job.error is None
    assert [c[0] for c in llm.calls[-1:]] == [planner.MacroPlanOut]
