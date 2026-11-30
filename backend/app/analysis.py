"""Deterministische Auswertungen auf Basis der Strava-Streams."""

from bisect import bisect_left

MAX_GAP_S = 30  # größere Lücken zwischen Messpunkten = Pause, nicht zählen


def zone_seconds(streams: dict | None, bounds: list[int] | None) -> list[int] | None:
    """Sekunden in Zone 1–5. bounds = Obergrenzen Z1–Z4 (inklusive)."""
    if not streams or not bounds:
        return None
    t, hr, moving = streams.get("time"), streams.get("heartrate"), streams.get("moving")
    if not t or not hr:
        return None
    out = [0] * 5
    for i in range(1, len(t)):
        if moving and not moving[i]:
            continue
        dt = t[i] - t[i - 1]
        if 0 < dt <= MAX_GAP_S and hr[i]:
            out[bisect_left(bounds, hr[i])] += dt
    return out
