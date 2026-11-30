from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app import gcal
from app.db import _migrate
from app.models import (
    Activity,
    Athlete,
    Block,
    Goal,
    MacroPlan,
    SessionResult,
    SessionTarget,
    TrainingSession,
)

TODAY = date.today()
BOUNDS = [130, 150, 165, 178]


class FakeCalendar:
    """In-Memory-Kalender mit Sync-Tokens wie die Google-API."""

    def __init__(self):
        self.events: dict[str, dict] = {}
        self.log: list[str] = []  # Event-IDs in Änderungsreihenfolge
        self.n = 0
        self.writes = 0

    def _touch(self, eid):
        self.log.append(eid)

    def changes(self, token):
        if token is None:
            return [e for e in self.events.values() if e.get("status") != "cancelled"], str(len(self.log))
        if not token.isdigit() or int(token) > len(self.log):
            raise gcal.SyncTokenExpired()
        ids = dict.fromkeys(self.log[int(token):])
        return [self.events[i] for i in ids if i in self.events], str(len(self.log))

    def insert(self, body):
        self.n += 1
        self.writes += 1
        eid = f"ev{self.n}"
        self.events[eid] = {**body, "id": eid, "status": "confirmed"}
        self._touch(eid)
        return self.events[eid]

    def update(self, eid, body):
        if eid not in self.events or self.events[eid]["status"] == "cancelled":
            return None
        self.writes += 1
        self.events[eid] = {**body, "id": eid, "status": "confirmed"}
        self._touch(eid)
        return self.events[eid]

    def delete(self, eid):
        if eid in self.events:
            self.events[eid]["status"] = "cancelled"
            self._touch(eid)

    # Aktionen der Nutzer im Kalender
    def find(self, sid):
        return next(
            (e for e in self.events.values()
             if (e.get("extendedProperties") or {}).get("private", {}).get(gcal.PROP) == str(sid) and e["status"] != "cancelled"),
            None,
        )

    def user_move(self, eid, d: date):
        self.events[eid]["start"] = {"date": d.isoformat()}
        self.events[eid]["end"] = {"date": (d + timedelta(days=1)).isoformat()}
        self._touch(eid)

    def user_delete(self, eid):
        self.delete(eid)

    def by_session(self, sid):
        return next(
            e for e in self.events.values()
            if e["extendedProperties"]["private"][gcal.PROP] == str(sid) and e["status"] != "cancelled"
        )


@pytest.fixture(autouse=True)
def configured(monkeypatch, tmp_path):
    sa = tmp_path / "sa.json"
    sa.write_text('{"client_email": "laufplan@projekt.iam.gserviceaccount.com"}')
    monkeypatch.setattr(gcal.settings, "google_calendar_id", "abc@group.calendar.google.com")
    monkeypatch.setattr(gcal.settings, "google_service_account_file", str(sa))


@pytest.fixture
def plan(engine):
    with Session(engine) as s:
        for a in s.scalars(select(Athlete)).all():
            a.hr_zone_bounds = BOUNDS
        s.add(MacroPlan(id=1, goal_id=1, created_at=datetime.now(UTC), model="t", summary=""))
        s.flush()
        s.add(Block(id=1, macro_plan_id=1, idx=0, name="B1", start_date=TODAY - timedelta(days=7), end_date=TODAY + timedelta(days=14), focus="", status="active"))
        s.add(Block(id=2, macro_plan_id=1, idx=1, name="B2", start_date=TODAY + timedelta(days=15), end_date=TODAY + timedelta(days=40), focus="", status="draft"))
        s.flush()
        steps = [
            {"label": "Einlaufen", "duration_min": 10, "distance_km": None, "hr_zone": 1},
            {"label": "4x4 min", "duration_min": 16, "distance_km": None, "hr_zone": 4},
        ]
        s.add(TrainingSession(id=1, block_id=1, date=TODAY - timedelta(days=1), kind="easy", title="Locker 5 km", distance_km=5.0, hr_zone=2, steps=[]))
        s.add(TrainingSession(id=2, block_id=1, date=TODAY + timedelta(days=2), kind="intervals", title="4x4 min", duration_min=45, hr_zone=4, steps=steps))
        s.add(TrainingSession(id=3, block_id=1, date=TODAY + timedelta(days=3), kind="easy", title="Solo locker", distance_km=4.0, hr_zone=2, steps=[], athlete_id=1))
        s.add(TrainingSession(id=4, block_id=2, date=TODAY + timedelta(days=16), kind="easy", title="Entwurf", distance_km=4.0, hr_zone=2, steps=[]))
        s.flush()
        s.add(SessionTarget(session_id=2, athlete_id=1, pace_min_s_km=300, pace_max_s_km=310, note=""))
        s.add(SessionTarget(session_id=2, athlete_id=2, pace_min_s_km=320, pace_max_s_km=330, note="ruhig starten"))
        s.commit()
    return engine


def run_sync(engine, cal):
    assert gcal.sync(engine, lambda: cal)


def test_push_creates_all_day_events_for_confirmed_blocks_only(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    assert len(cal.events) == 3  # Entwurfsblock nicht
    ev = cal.by_session(2)
    assert ev["start"] == {"date": (TODAY + timedelta(days=2)).isoformat()}
    assert ev["end"] == {"date": (TODAY + timedelta(days=3)).isoformat()}
    assert ev["summary"] == "Lauf: 4x4 min"
    assert "Frederik: HF 166–178 · 5:00–5:10 /km" in ev["description"]
    assert "Hannah: HF 166–178 · 5:20–5:30 /km · ruhig starten" in ev["description"]
    assert "2. 4x4 min – 16 min (Z4)" in ev["description"]
    assert cal.by_session(3)["summary"] == "Lauf Frederik solo: Solo locker"
    # Zweiter Abgleich ändert nichts
    writes = cal.writes
    run_sync(plan, cal)
    assert cal.writes == writes


def test_event_has_no_goal_information(plan):
    with Session(plan) as s:
        g = s.scalars(select(Goal)).one()
        g.name = "Geheimer Wettkampf"
        s.commit()
    cal = FakeCalendar()
    run_sync(plan, cal)
    assert all("Geheimer" not in e["summary"] + e["description"] for e in cal.events.values())


def test_app_move_updates_event(plan, client):
    cal = FakeCalendar()
    run_sync(plan, cal)
    eid = cal.by_session(2)["id"]
    new = TODAY + timedelta(days=4)
    with Session(plan) as s:
        s.get(TrainingSession, 2).date = new
        s.commit()
    run_sync(plan, cal)
    assert cal.events[eid]["start"] == {"date": new.isoformat()}


def test_own_writes_are_not_mistaken_for_moves(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    run_sync(plan, cal)  # Änderungsliste enthält jetzt die eigenen Einfügungen
    with Session(plan) as s:
        assert s.get(TrainingSession, 2).date == TODAY + timedelta(days=2)


def test_calendar_move_updates_session_and_results(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    # Hannah ist vorgestern statt gestern gelaufen; Termin wird im Kalender zurückgeschoben
    with Session(plan) as s:
        start = datetime.combine(TODAY - timedelta(days=2), datetime.min.time()).replace(hour=9)
        s.add(Activity(id=50, athlete_id=2, name="Lauf", sport_type="Run", start_date=start.replace(tzinfo=UTC),
                       start_date_local=start, distance_m=5000, moving_time_s=1800, details_fetched=True))
        s.commit()
    cal.user_move(cal.by_session(1)["id"], TODAY - timedelta(days=2))
    run_sync(plan, cal)
    with Session(plan) as s:
        assert s.get(TrainingSession, 1).date == TODAY - timedelta(days=2)
        assert s.get(SessionResult, (1, 2)).activity_id == 50


def test_calendar_delete_marks_skipped_and_is_not_recreated(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    with Session(plan) as s:
        start = datetime.combine(TODAY - timedelta(days=1), datetime.min.time()).replace(hour=18)
        s.add(Activity(id=51, athlete_id=1, name="Lauf", sport_type="Run", start_date=start.replace(tzinfo=UTC),
                       start_date_local=start, distance_m=5000, moving_time_s=1800, details_fetched=True))
        s.commit()
        from app.results import recompute
        recompute(s)
    cal.user_delete(cal.by_session(1)["id"])
    run_sync(plan, cal)
    with Session(plan) as s:
        x = s.get(TrainingSession, 1)
        assert x.gcal_removed and x.gcal_event_id is None
        assert s.get(SessionResult, (1, 1)).activity_id == 51  # Frederik ist gelaufen: bleibt
        assert s.get(SessionResult, (1, 2)).status == "skipped"
    run_sync(plan, cal)
    assert sum(1 for e in cal.events.values() if e["status"] != "cancelled") == 2


def test_foreign_events_are_ignored(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    cal.insert({"summary": "Geburtstag", "start": {"date": TODAY.isoformat()}, "end": {"date": TODAY.isoformat()}})
    run_sync(plan, cal)
    with Session(plan) as s:
        assert s.get(TrainingSession, 1).date == TODAY - timedelta(days=1)


def test_expired_sync_token_triggers_full_resync(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    with Session(plan) as s:
        s.merge(gcal.KeyValue(key="gcal_sync_token", value="999"))
        s.commit()
    cal.user_move(cal.by_session(2)["id"], TODAY + timedelta(days=5))
    run_sync(plan, cal)
    with Session(plan) as s:
        assert s.get(TrainingSession, 2).date == TODAY + timedelta(days=5)
        assert gcal.status(s)["last_error"] is None


def test_events_removed_when_block_no_longer_current(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    with Session(plan) as s:
        s.get(MacroPlan, 1).is_current = False
        s.commit()
    run_sync(plan, cal)
    assert all(e["status"] == "cancelled" for e in cal.events.values())


def test_errors_are_reported(plan):
    class Broken(FakeCalendar):
        def insert(self, body):
            raise gcal.CalendarError("Google-Kalender 403: Forbidden")

    run_sync(plan, Broken())
    with Session(plan) as s:
        assert "403" in gcal.status(s)["last_error"]


def test_not_configured_does_nothing(plan, monkeypatch):
    monkeypatch.setattr(gcal.settings, "google_calendar_id", "")
    assert gcal.sync(plan, FakeCalendar) is False


def test_status_api(client, plan):
    st = client.get("/api/calendar/status").json()
    assert st["configured"] and st["service_account_email"].startswith("laufplan@")
    assert st["sessions"] == 3 and st["events"] == 0


def test_migration_adds_and_drops_columns(engine):
    with engine.begin() as c:
        c.exec_driver_sql("ALTER TABLE trainingsession DROP COLUMN gcal_hash")
        c.exec_driver_sql("ALTER TABLE trainingsession ADD COLUMN time VARCHAR")
    _migrate(engine)
    with engine.begin() as c:
        cols = [r[1] for r in c.exec_driver_sql("PRAGMA table_info(trainingsession)")]
    assert "gcal_hash" in cols and "time" not in cols


def live(cal):
    return [e for e in cal.events.values() if e["status"] != "cancelled"]


def test_content_changes_update_same_event_never_duplicate(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    eid = cal.by_session(2)["id"]
    with Session(plan) as s:
        x = s.get(TrainingSession, 2)
        x.title, x.duration_min = "5x3 min", 40
        s.get(SessionTarget, (2, 1)).pace_min_s_km = 295
        s.get(Athlete, 2).hr_zone_bounds = [135, 155, 168, 180]
        s.commit()
    run_sync(plan, cal)
    assert len(live(cal)) == 3 and cal.n == 3  # keine neuen Termine
    ev = cal.events[eid]
    assert ev["summary"] == "Lauf: 5x3 min" and "4:55–5:10 /km" in ev["description"]
    assert "Hannah: HF 169–180" in ev["description"]


def test_lost_event_id_reuses_existing_event(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    with Session(plan) as s:  # z. B. Absturz zwischen Anlegen und Speichern
        for x in s.scalars(select(TrainingSession)).all():
            x.gcal_event_id = x.gcal_hash = None
        s.commit()
    run_sync(plan, cal)
    assert len(live(cal)) == 3 and cal.n == 3


def test_event_deleted_by_hand_outside_sync_is_recreated_once(plan):
    cal = FakeCalendar()
    run_sync(plan, cal)
    eid = cal.by_session(3)["id"]
    del cal.events[eid]  # verschwindet ohne Eintrag in der Änderungsliste
    with Session(plan) as s:
        s.get(TrainingSession, 3).title = "Solo locker 5 km"
        s.commit()
    run_sync(plan, cal)
    run_sync(plan, cal)
    assert len(live(cal)) == 3
