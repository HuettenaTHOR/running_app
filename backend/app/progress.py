"""Fortschritt: Prognose der Wettkampfzeit und Pace pro HF-Zone über die Wochen."""

from datetime import date, datetime, timedelta

from sqlmodel import Session, select

from .analysis import RUN_TYPES, weighted_median, zone_speed_samples
from .models import Activity, Athlete, Goal, SessionResult, TrainingSession

RIEGEL = 1.06
# Strava-Bestzeiten, die in die Prognose eingehen (kürzere sind zu ungenau)
EFFORTS = {"5K": 5000, "10K": 10000, "15K": 15000, "Half-Marathon": 21097.5}
MIN_TEST_M = 3000
TREND_WINDOW = timedelta(weeks=8)
MIN_ZONE_MINUTES = 10


def riegel(t1: float, d1: float, d2: float) -> float:
    """Zeit über d2 aus Zeit t1 über d1 (Riegel-Formel)."""
    return t1 * (d2 / d1) ** RIEGEL


def _fmt(sec: float) -> str:
    s = round(sec)
    h, rest = divmod(s, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def predictions(s: Session, athlete: Athlete, target_m: float, since: datetime) -> list[dict]:
    """Einzelne Prognosepunkte aus Testläufen und Strava-Bestzeiten."""
    runs = s.scalars(
        select(Activity).where(
            Activity.athlete_id == athlete.id,
            Activity.sport_type.in_(RUN_TYPES),
            Activity.start_date_local >= since,
        )
    ).all()
    test_acts = set(
        s.scalars(
            select(SessionResult.activity_id)
            .join(TrainingSession, TrainingSession.id == SessionResult.session_id)
            .where(
                SessionResult.athlete_id == athlete.id,
                SessionResult.activity_id.is_not(None),
                TrainingSession.is_test,
            )
        ).all()
    )
    out = []
    for a in runs:
        d = a.start_date_local.date()
        if a.id in test_acts and a.distance_m >= MIN_TEST_M and a.moving_time_s:
            out.append(
                {
                    "date": d,
                    "predicted_s": round(riegel(a.moving_time_s, a.distance_m, target_m)),
                    "source": "test",
                    "basis": f"Test {a.distance_m / 1000:.1f} km in {_fmt(a.moving_time_s)}".replace(".", ","),
                }
            )
            continue
        best = None
        for e in a.best_efforts or []:
            dist = EFFORTS.get(e["name"])
            if dist:
                p = riegel(e["elapsed_time"], dist, target_m)
                if best is None or p < best[0]:
                    best = (p, f"{dist / 1000:g} km in {_fmt(e['elapsed_time'])}".replace(".", ","))
        if best:
            out.append({"date": d, "predicted_s": round(best[0]), "source": "best_effort", "basis": best[1]})
    return sorted(out, key=lambda p: p["date"])


def trend(points: list[dict], weeks: list[date]) -> list[dict]:
    """Pro Woche die beste Prognose der letzten 8 Wochen."""
    out = []
    for w in weeks:
        end = w + timedelta(days=6)
        window = [p for p in points if end - TREND_WINDOW < p["date"] <= end]
        if window:
            best = min(window, key=lambda p: p["predicted_s"])
            out.append({"week_start": w, "predicted_s": best["predicted_s"], "basis": best["basis"]})
    return out


def zone_paces(s: Session, athlete: Athlete, weeks: list[date], zones=(2, 3, 4)) -> dict[int, list[dict]]:
    """Gewichteter Median der Pace pro Woche und Zone (ohne Aufwärmphase)."""
    from .strava import unpack_streams

    samples: dict[tuple[date, int], list] = {}
    if athlete.hr_zone_bounds:
        runs = s.scalars(
            select(Activity).where(
                Activity.athlete_id == athlete.id,
                Activity.sport_type.in_(RUN_TYPES),
                Activity.streams.is_not(None),
                Activity.start_date_local >= datetime.combine(weeks[0], datetime.min.time()),
            )
        ).all()
        for a in runs:
            streams = unpack_streams(a.streams)
            w = _monday(a.start_date_local.date())
            for z in zones:
                samples.setdefault((w, z), []).extend(zone_speed_samples(streams, athlete.hr_zone_bounds, z))
    out: dict[int, list[dict]] = {}
    for z in zones:
        series = []
        for w in weeks:
            sm = samples.get((w, z), [])
            minutes = sum(dt for _, dt in sm) / 60
            if minutes >= MIN_ZONE_MINUTES:
                series.append({"week_start": w, "pace_s_km": round(1000 / weighted_median(sm)), "minutes": round(minutes)})
        out[z] = series
    return out


def progress(s: Session, today: date, weeks: int = 26) -> dict:
    goal = s.scalars(select(Goal).where(Goal.is_active)).first()
    week_list = [_monday(today) - timedelta(weeks=weeks - 1 - i) for i in range(weeks)]
    since = datetime.combine(week_list[0] - TREND_WINDOW, datetime.min.time())
    athletes = []
    for a in s.scalars(select(Athlete).order_by(Athlete.id)).all():
        pts = predictions(s, a, goal.distance_m, since) if goal else []
        athletes.append(
            {
                "athlete_id": a.id,
                "tests": [p for p in pts if p["source"] == "test" and p["date"] >= week_list[0]],
                "trend": trend(pts, week_list),
                "zone_pace": zone_paces(s, a, week_list),
            }
        )
    return {
        "goal": {"name": goal.name, "distance_m": goal.distance_m, "target_time_s": goal.target_time_s} if goal else None,
        "weeks": week_list,
        "athletes": athletes,
    }
