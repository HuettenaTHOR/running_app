"""Soll/Ist-Abgleich: Läufe den geplanten Einheiten zuordnen und bewerten (deterministisch)."""

from datetime import date, datetime, timedelta

from sqlalchemy import delete
from sqlmodel import Session, select

from .analysis import RUN_TYPES, _samples, hr_range
from .models import Activity, Athlete, Block, MacroPlan, Preferences, SessionResult, SessionTarget, TrainingSession

EASY_KINDS = {"easy", "long", "recovery", "strides"}
QUALITY_KINDS = {"intervals", "tempo"}
PACE_TOLERANCE_S = 10  # s/km Toleranz um das Pace-Fenster


def _participates(x: TrainingSession, athlete_id: int) -> bool:
    return x.athlete_id is None or x.athlete_id == athlete_id


# --- Bewertung --------------------------------------------------------------


def evaluate(
    x: TrainingSession,
    athlete: Athlete,
    act: Activity,
    streams: dict | None,
    target: SessionTarget | None,
    prefs: Preferences,
) -> dict:
    """Bewertet einen Lauf gegen eine geplante Einheit."""
    volume = None
    if x.distance_km:
        volume = act.distance_m / 1000 / x.distance_km
    elif x.duration_min:
        volume = act.moving_time_s / (x.duration_min * 60)

    quality, label = None, None
    samples = list(_samples(streams))
    bounds = athlete.hr_zone_bounds

    if x.kind in EASY_KINDS and x.hr_zone and bounds and samples:
        upper = hr_range(x.hr_zone, bounds)[1]
        total = sum(dt for _, dt, _, _ in samples)
        below = sum(dt for _, dt, hr, _ in samples if upper is None or hr <= upper)
        quality, label = below / total if total else None, f"Zeit bis Z{x.hr_zone}"

    elif x.kind in QUALITY_KINDS and samples:
        work_s = sum(st["duration_min"] * 60 for st in x.steps if (st.get("hr_zone") or 0) >= 3 and st.get("duration_min"))
        if not work_s and x.duration_min and (x.hr_zone or 0) >= 3:
            work_s = x.duration_min * 60
        if work_s and target and (target.pace_min_s_km or target.pace_max_s_km):
            fast = (target.pace_min_s_km or target.pace_max_s_km) - PACE_TOLERANCE_S
            slow = (target.pace_max_s_km or target.pace_min_s_km) + PACE_TOLERANCE_S
            in_window = sum(dt for _, dt, _, v in samples if v and fast <= 1000 / v <= slow)
            quality, label = min(in_window / work_s, 1.0), "Belastung im Pace-Fenster"
        elif work_s and bounds:
            zone = max((st.get("hr_zone") or 0) for st in x.steps) if x.steps else (x.hr_zone or 3)
            lower = hr_range(zone, bounds)[0] or 0
            hard = sum(dt for _, dt, hr, _ in samples if hr >= lower)
            quality, label = min(hard / work_s, 1.0), f"Belastung ab Z{zone}"

    ok_volume = volume is None or volume * 100 >= prefs.distance_threshold_pct
    ok_quality = quality is None or quality * 100 >= prefs.zone_time_threshold_pct
    return {
        "status": "done" if ok_volume and ok_quality else "partial",
        "volume_pct": round(volume * 100) if volume is not None else None,
        "quality_pct": round(quality * 100) if quality is not None else None,
        "quality_label": label,
    }


# --- Zuordnung --------------------------------------------------------------


def _active_sessions(s: Session, until: date) -> list[TrainingSession]:
    macro = s.scalars(select(MacroPlan).where(MacroPlan.is_current)).first()
    if not macro:
        return []
    block_ids = s.scalars(select(Block.id).where(Block.macro_plan_id == macro.id, Block.status == "active")).all()
    return s.scalars(
        select(TrainingSession)
        .where(TrainingSession.block_id.in_(block_ids), TrainingSession.date <= until)
        .order_by(TrainingSession.date, TrainingSession.id)
    ).all()


def _planned_km(x: TrainingSession) -> float:
    return x.distance_km or (x.duration_min or 0) / 6  # grob 6 min/km


def auto_match(sessions: list[TrainingSession], runs: list[Activity]) -> dict[int, Activity]:
    """Einheit -> Lauf am selben Tag. Mehrere am selben Tag: Paare mit der ähnlichsten Distanz zuerst."""
    runs_by_date: dict[date, list[Activity]] = {}
    for r in runs:
        runs_by_date.setdefault(r.start_date_local.date(), []).append(r)
    sessions_by_date: dict[date, list[TrainingSession]] = {}
    for x in sessions:
        sessions_by_date.setdefault(x.date, []).append(x)
    out: dict[int, Activity] = {}
    for d, day_sessions in sessions_by_date.items():
        pairs = sorted(
            ((abs(r.distance_m / 1000 - _planned_km(x)), x.id, r) for x in day_sessions for r in runs_by_date.get(d, [])),
            key=lambda p: (p[0], p[1]),
        )
        used: set[int] = set()
        for _, sid, r in pairs:
            if sid not in out and r.id not in used:
                out[sid] = r
                used.add(r.id)
    return out


def recompute(s: Session, today: date | None = None) -> None:
    """Alle Ergebnisse der bestätigten Blöcke neu berechnen. Manuelle Einträge bleiben."""
    from .strava import unpack_streams

    today = today or date.today()
    sessions = _active_sessions(s, today)
    session_ids = [x.id for x in sessions]
    prefs = s.get(Preferences, 1)
    s.execute(delete(SessionResult).where(SessionResult.manual == False))  # noqa: E712
    manual = {(r.session_id, r.athlete_id): r for r in s.scalars(select(SessionResult)).all()}
    targets = {
        (t.session_id, t.athlete_id): t
        for t in s.scalars(select(SessionTarget).where(SessionTarget.session_id.in_(session_ids))).all()
    }

    for athlete in s.scalars(select(Athlete)).all():
        mine = [x for x in sessions if _participates(x, athlete.id)]
        if not mine:
            continue
        runs = s.scalars(
            select(Activity).where(
                Activity.athlete_id == athlete.id,
                Activity.sport_type.in_(RUN_TYPES),
                Activity.start_date_local >= datetime.combine(mine[0].date, datetime.min.time()),
            )
        ).all()
        taken = {r.activity_id for (_, aid), r in manual.items() if aid == athlete.id and r.activity_id}
        free_sessions = [x for x in mine if (x.id, athlete.id) not in manual]
        matches = auto_match(free_sessions, [r for r in runs if r.id not in taken])
        for x in mine:
            row = manual.get((x.id, athlete.id))
            act = s.get(Activity, row.activity_id) if row and row.activity_id else matches.get(x.id)
            if row and row.status == "skipped":
                continue
            if act is None:
                continue
            ev = evaluate(x, athlete, act, unpack_streams(act.streams), targets.get((x.id, athlete.id)), prefs)
            if row is None:
                row = SessionResult(session_id=x.id, athlete_id=athlete.id, activity_id=act.id, **ev)
                s.add(row)
            else:
                for k, v in ev.items():
                    setattr(row, k, v)
    s.commit()


def set_manual(s: Session, session_id: int, athlete_id: int, activity_id: int | None, skipped: bool) -> None:
    row = s.get(SessionResult, (session_id, athlete_id)) or SessionResult(
        session_id=session_id, athlete_id=athlete_id, status="skipped"
    )
    row.manual = True
    row.activity_id = None if skipped else activity_id
    row.status = "skipped" if skipped else "done"
    row.volume_pct = row.quality_pct = row.quality_label = None
    s.add(row)
    s.commit()
    recompute(s)


def reset_manual(s: Session, session_id: int, athlete_id: int) -> None:
    row = s.get(SessionResult, (session_id, athlete_id))
    if row:
        s.delete(row)
        s.commit()
    recompute(s)


def status_for(x: TrainingSession, row: SessionResult | None, today: date) -> str:
    """planned | done | partial | missed | skipped"""
    if row:
        return row.status
    return "missed" if x.date < today else "planned"


def candidates(s: Session, x: TrainingSession, athlete_id: int, days: int = 3) -> list[Activity]:
    """Läufe rund um den Termin für die manuelle Zuordnung."""
    lo = datetime.combine(x.date - timedelta(days=days), datetime.min.time())
    hi = datetime.combine(x.date + timedelta(days=days + 1), datetime.min.time())
    return s.scalars(
        select(Activity)
        .where(
            Activity.athlete_id == athlete_id,
            Activity.sport_type.in_(RUN_TYPES),
            Activity.start_date_local >= lo,
            Activity.start_date_local < hi,
        )
        .order_by(Activity.start_date_local)
    ).all()
