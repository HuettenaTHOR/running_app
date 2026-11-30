"""Deterministische Auswertungen auf Basis der Strava-Daten."""

from bisect import bisect_left
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlmodel import Session, select

from .models import Activity, Athlete

MAX_GAP_S = 30  # größere Lücken zwischen Messpunkten = Pause, nicht zählen
WARMUP_S = 600  # erste 10 min (HF-Anstieg) für Pace@Zone ignorieren
RUN_TYPES = {"Run", "TrailRun", "VirtualRun"}
BEST_EFFORT_NAMES = {"1K": "1 km", "5K": "5 km", "10K": "10 km", "Half-Marathon": "Halbmarathon"}


def zone_of(hr: float, bounds: list[int]) -> int:
    """Zone 1-5 für eine Herzfrequenz. bounds = Obergrenzen Z1-Z4 (inklusive)."""
    return bisect_left(bounds, hr) + 1


def hr_range(zone: int, bounds: list[int] | None) -> tuple[int | None, int | None] | None:
    """(untere, obere) Grenze einer Zone in bpm; None = offen."""
    if not bounds or not 1 <= zone <= 5:
        return None
    lo = bounds[zone - 2] + 1 if zone > 1 else None
    hi = bounds[zone - 1] if zone < 5 else None
    return lo, hi


def _samples(streams: dict | None):
    """(t, dt, hr, speed) für bewegte, lückenlose Messpunkte."""
    if not streams:
        return
    t, hr = streams.get("time"), streams.get("heartrate")
    if not t or not hr:
        return
    moving = streams.get("moving")
    speed = streams.get("velocity_smooth")
    for i in range(1, len(t)):
        if moving and not moving[i]:
            continue
        dt = t[i] - t[i - 1]
        if 0 < dt <= MAX_GAP_S and hr[i]:
            yield t[i], dt, hr[i], speed[i] if speed else None


def zone_seconds(streams: dict | None, bounds: list[int] | None) -> list[int] | None:
    """Sekunden in Zone 1-5."""
    if not bounds:
        return None
    out = [0] * 5
    found = False
    for _, dt, hr, _ in _samples(streams):
        out[zone_of(hr, bounds) - 1] += dt
        found = True
    return out if found else None


def zone_speed_samples(streams: dict | None, bounds: list[int] | None, zone: int) -> list[tuple[float, int]]:
    """(Geschwindigkeit m/s, Dauer s) aller Messpunkte in einer Zone, ohne Aufwärmphase."""
    if not bounds:
        return []
    return [
        (v, dt)
        for t, dt, hr, v in _samples(streams)
        if t > WARMUP_S and v and v > 0.5 and zone_of(hr, bounds) == zone
    ]


def weighted_median(samples: list[tuple[float, int]]) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples)
    half = sum(w for _, w in ordered) / 2
    acc = 0
    for v, w in ordered:
        acc += w
        if acc >= half:
            return v
    return ordered[-1][0]


def format_pace(speed_ms: float | None) -> str | None:
    if not speed_ms:
        return None
    s = round(1000 / speed_ms)
    return f"{s // 60}:{s % 60:02d}"


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def athlete_summary(s: Session, athlete: Athlete, today: date, weeks: int = 26) -> dict:
    """Kompakte Trainingshistorie einer Person als Input für den Planer."""
    from .strava import unpack_streams

    since = _monday(today) - timedelta(weeks=weeks - 1)
    acts = s.scalars(
        select(Activity)
        .where(Activity.athlete_id == athlete.id, Activity.start_date_local >= datetime.combine(since, datetime.min.time()))
        .order_by(Activity.start_date_local)
    ).all()
    runs = [a for a in acts if a.sport_type in RUN_TYPES]

    week_data: dict[date, dict] = {
        since + timedelta(weeks=i): {"run_km": 0.0, "runs": 0, "longest_run_km": 0.0, "other_hours": defaultdict(float)}
        for i in range(weeks)
    }
    for a in acts:
        w = week_data.get(_monday(a.start_date_local.date()))
        if w is None:
            continue
        if a.sport_type in RUN_TYPES:
            km = a.distance_m / 1000
            w["run_km"] += km
            w["runs"] += 1
            w["longest_run_km"] = max(w["longest_run_km"], km)
        else:
            w["other_hours"][a.sport_type] += a.moving_time_s / 3600

    weekly = [
        {
            "week_start": wk.isoformat(),
            "run_km": round(w["run_km"], 1),
            "runs": w["runs"],
            "longest_run_km": round(w["longest_run_km"], 1),
            "other_hours": {k: round(v, 1) for k, v in w["other_hours"].items()},
        }
        for wk, w in week_data.items()
    ]

    def avg_km(n: int) -> float:
        # letzte n abgeschlossene Wochen (aktuelle Woche ausgenommen)
        done = weekly[:-1][-n:]
        return round(sum(w["run_km"] for w in done) / len(done), 1) if done else 0.0

    # Pace in Zone 2 pro Monat
    by_month: dict[str, list] = defaultdict(list)
    recent = []
    for a in runs:
        streams = unpack_streams(a.streams)
        by_month[a.start_date_local.strftime("%Y-%m")] += zone_speed_samples(streams, athlete.hr_zone_bounds, 2)
        recent.append((a, streams))
    pace_z2 = [
        {"month": m, "pace_min_km": format_pace(weighted_median(sm)), "minutes_in_z2": round(sum(w for _, w in sm) / 60)}
        for m, sm in sorted(by_month.items())
        if sm
    ]

    best: dict[str, tuple[int, str]] = {}
    for a in runs:
        for e in a.best_efforts or []:
            label = BEST_EFFORT_NAMES.get(e["name"])
            if label and (label not in best or e["elapsed_time"] < best[label][0]):
                best[label] = (e["elapsed_time"], a.start_date_local.date().isoformat())

    def fmt_time(sec: int) -> str:
        h, rest = divmod(sec, 3600)
        return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"

    last_runs = []
    for a, streams in recent[-10:]:
        zs = zone_seconds(streams, athlete.hr_zone_bounds)
        total = sum(zs) if zs else 0
        last_runs.append(
            {
                "date": a.start_date_local.date().isoformat(),
                "km": round(a.distance_m / 1000, 1),
                "pace_min_km": format_pace(a.distance_m / a.moving_time_s) if a.moving_time_s else None,
                "avg_hr": round(a.average_hr) if a.average_hr else None,
                "zone_pct": [round(z / total * 100) for z in zs] if total else None,
            }
        )

    return {
        "name": athlete.name,
        "slug": athlete.slug,
        "has_strava_data": bool(acts),
        "hr_zone_upper_bounds_z1_to_z4": athlete.hr_zone_bounds,
        "constraints_and_fixed_appointments": athlete.constraints_text or None,
        "avg_weekly_run_km_last_4_weeks": avg_km(4),
        "avg_weekly_run_km_last_12_weeks": avg_km(12),
        "longest_run_km_last_8_weeks": max((w["longest_run_km"] for w in weekly[-8:]), default=0),
        "weekly": weekly,
        "pace_in_z2_by_month": pace_z2,
        "best_efforts_6_months": {k: f"{fmt_time(v[0])} ({v[1]})" for k, v in best.items()},
        "last_runs": last_runs,
    }
