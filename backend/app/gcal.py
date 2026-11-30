"""Google-Kalender: Einheiten als ganztägige Termine, Verschieben/Löschen im Kalender zurück in die App."""

import hashlib
import json
import logging
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from .analysis import hr_range
from .config import settings
from .models import (
    Athlete,
    Block,
    KeyValue,
    MacroPlan,
    SessionResult,
    SessionTarget,
    TrainingSession,
)

log = logging.getLogger(__name__)

API_URL = "https://www.googleapis.com/calendar/v3"
SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
PROP = "laufplan_session"
KIND_LABELS = {
    "easy": "Locker",
    "long": "Lang",
    "intervals": "Intervalle",
    "tempo": "Tempo",
    "recovery": "Regeneration",
    "strides": "Steigerungen",
    "test": "Test",
    "race": "Wettkampf",
}


class CalendarError(Exception):
    pass


class SyncTokenExpired(Exception):
    pass


class GoogleCalendar:
    def __init__(self, http: httpx.Client, token: Callable[[], str], calendar_id: str):
        self.http = http
        self.token = token
        self.base = f"{API_URL}/calendars/{quote(calendar_id, safe='')}/events"

    def _req(self, method: str, url: str, **kw) -> httpx.Response:
        r = self.http.request(method, url, headers={"Authorization": f"Bearer {self.token()}"}, **kw)
        if r.status_code == 410:
            raise SyncTokenExpired()
        if r.status_code >= 400 and not (method == "DELETE" and r.status_code in (404, 410)):
            try:
                msg = r.json()["error"]["message"]
            except Exception:  # noqa: BLE001
                msg = r.text[:200]
            raise CalendarError(f"Google-Kalender {r.status_code}: {msg}")
        return r

    def changes(self, sync_token: str | None) -> tuple[list[dict], str]:
        """Geänderte Termine seit sync_token (ohne Token: alle). Liefert (Termine, neuer Token)."""
        events, page = [], None
        while True:
            # Sync-Token lässt sich nicht mit Filtern kombinieren; fremde Termine werden beim Auswerten ignoriert
            params = {"maxResults": 250, "singleEvents": "true"}
            if sync_token:
                params["syncToken"] = sync_token
            if page:
                params["pageToken"] = page
            data = self._req("GET", self.base, params=params).json()
            events += data.get("items", [])
            page = data.get("nextPageToken")
            if not page:
                return events, data["nextSyncToken"]

    def find(self, session_id: int) -> dict | None:
        """Vorhandenen Termin einer Einheit suchen (Schutz vor Duplikaten)."""
        params = {"privateExtendedProperty": f"{PROP}={session_id}", "maxResults": 5}
        items = self._req("GET", self.base, params=params).json().get("items", [])
        return next((e for e in items if e.get("status") != "cancelled"), None)

    def insert(self, body: dict) -> dict:
        return self._req("POST", self.base, json=body).json()

    def update(self, event_id: str, body: dict) -> dict | None:
        r = self.http.request(
            "PUT", f"{self.base}/{event_id}", headers={"Authorization": f"Bearer {self.token()}"}, json=body
        )
        if r.status_code in (404, 410):
            return None  # Termin existiert nicht mehr
        if r.status_code >= 400:
            raise CalendarError(f"Google-Kalender {r.status_code}: {r.text[:200]}")
        return r.json()

    def delete(self, event_id: str) -> None:
        self._req("DELETE", f"{self.base}/{event_id}")


# --- Konfiguration ------------------------------------------------------------


def service_account_email() -> str | None:
    p = Path(settings.google_service_account_file)
    try:
        return json.loads(p.read_text())["client_email"] if p.is_file() else None
    except (OSError, ValueError, KeyError):
        return None


def is_configured() -> bool:
    return bool(settings.google_calendar_id) and service_account_email() is not None


_creds = None


def _token() -> str:
    global _creds
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    if _creds is None:
        _creds = service_account.Credentials.from_service_account_file(
            settings.google_service_account_file, scopes=SCOPES
        )
    if not _creds.valid:
        _creds.refresh(Request())
    return _creds.token


def default_calendar() -> GoogleCalendar:
    return GoogleCalendar(httpx.Client(timeout=30), _token, settings.google_calendar_id)


# --- Termininhalt -------------------------------------------------------------


def _pace(sec: int) -> str:
    return f"{sec // 60}:{sec % 60:02d}"


def event_body(x: TrainingSession, athletes: list[Athlete], targets: dict) -> dict:
    """Ganztägiger Termin. Enthält bewusst keine Angaben zum Wettkampfziel."""
    solo = next((a for a in athletes if a.id == x.athlete_id), None)
    summary = f"Lauf: {x.title}" if not solo else f"Lauf {solo.name} solo: {x.title}"

    head = [KIND_LABELS.get(x.kind, x.kind)]
    if x.distance_km:
        head.append(f"{x.distance_km:g} km".replace(".", ","))
    if x.duration_min:
        head.append(f"{x.duration_min} min")
    if x.hr_zone:
        head.append(f"Zone {x.hr_zone}")
    lines = [" · ".join(head)]
    if x.description:
        lines.append(x.description)
    lines.append("")
    for a in athletes:
        if x.athlete_id is not None and x.athlete_id != a.id:
            continue
        parts = []
        rng = hr_range(x.hr_zone, a.hr_zone_bounds) if x.hr_zone else None
        if rng:
            lo, hi = rng
            parts.append(f"HF {lo}–{hi}" if lo and hi else f"HF ≤ {hi}" if hi else f"HF ≥ {lo}")
        t = targets.get((x.id, a.id))
        if t and (t.pace_min_s_km or t.pace_max_s_km):
            fast, slow = t.pace_min_s_km or t.pace_max_s_km, t.pace_max_s_km or t.pace_min_s_km
            parts.append(f"{_pace(fast)}–{_pace(slow)} /km" if fast != slow else f"{_pace(fast)} /km")
        if t and t.note:
            parts.append(t.note)
        if parts:
            lines.append(f"{a.name}: " + " · ".join(parts))
    if len(x.steps) > 1:
        lines += ["", "Ablauf:"]
        for i, st in enumerate(x.steps, 1):
            vol = " / ".join(
                v for v in [f"{st['distance_km']:g} km" if st.get("distance_km") else "", f"{st['duration_min']:g} min" if st.get("duration_min") else ""] if v
            )
            zone = f" (Z{st['hr_zone']})" if st.get("hr_zone") else ""
            lines.append(f"{i}. {st['label']}{' – ' + vol if vol else ''}{zone}")
    lines += ["", "Verschieben im Kalender wird in die Lauf-App übernommen. Termin löschen = Einheit ausgelassen."]
    lines.append(settings.public_base_url)

    return {
        "summary": summary,
        "description": "\n".join(lines),
        "start": {"date": x.date.isoformat()},
        "end": {"date": (x.date + timedelta(days=1)).isoformat()},
        "transparency": "transparent",
        "extendedProperties": {"private": {PROP: str(x.id)}},
    }


def _hash(body: dict) -> str:
    return hashlib.sha1(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# --- Abgleich -----------------------------------------------------------------


def _kv(s: Session, key: str) -> str | None:
    row = s.get(KeyValue, key)
    return row.value if row else None


def _set_kv(s: Session, key: str, value: str | None) -> None:
    s.merge(KeyValue(key=key, value=value))


def _synced_sessions(s: Session) -> list[TrainingSession]:
    """Einheiten bestätigter Blöcke des aktuellen Plans."""
    macro = s.scalars(select(MacroPlan).where(MacroPlan.is_current)).first()
    if not macro:
        return []
    block_ids = s.scalars(select(Block.id).where(Block.macro_plan_id == macro.id, Block.status == "active")).all()
    return s.scalars(select(TrainingSession).where(TrainingSession.block_id.in_(block_ids))).all()


def _event_date(ev: dict) -> date | None:
    start = ev.get("start") or {}
    if "date" in start:
        return date.fromisoformat(start["date"])
    if "dateTime" in start:
        return datetime.fromisoformat(start["dateTime"]).date()
    return None


def pull(s: Session, cal: GoogleCalendar, today: date) -> bool:
    """Änderungen aus dem Kalender übernehmen. True, wenn sich Einheiten geändert haben."""
    token = _kv(s, "gcal_sync_token")
    try:
        events, next_token = cal.changes(token)
    except SyncTokenExpired:
        events, next_token = cal.changes(None)

    changed = False
    for ev in events:
        sid = ((ev.get("extendedProperties") or {}).get("private") or {}).get(PROP)
        x = s.get(TrainingSession, int(sid)) if sid and sid.isdigit() else None
        if x is None:
            x = s.scalars(select(TrainingSession).where(TrainingSession.gcal_event_id == ev["id"])).first()
        if x is None or x.gcal_event_id != ev["id"]:
            continue  # fremder oder veralteter Termin

        if ev.get("status") == "cancelled":
            x.gcal_event_id, x.gcal_hash, x.gcal_date, x.gcal_removed = None, None, None, True
            _mark_skipped(s, x)
            changed = True
            continue
        new_date = _event_date(ev)
        # Eigene Schreibvorgänge tauchen ebenfalls als Änderung auf: nur ein Datum, das die App
        # nicht selbst geschrieben hat, ist eine Verschiebung durch Nutzer.
        if new_date and new_date != x.gcal_date:
            log.info("Kalender: %s von %s auf %s verschoben", x.title, x.date, new_date)
            x.date = x.gcal_date = new_date
            changed = True

    _set_kv(s, "gcal_sync_token", next_token)
    s.commit()
    return changed


def _mark_skipped(s: Session, x: TrainingSession) -> None:
    """Gelöschter Termin = ausgelassen, außer jemand ist die Einheit schon gelaufen."""
    ids = [x.athlete_id] if x.athlete_id else s.scalars(select(Athlete.id)).all()
    for aid in ids:
        row = s.get(SessionResult, (x.id, aid))
        if row and row.activity_id:
            continue
        row = row or SessionResult(session_id=x.id, athlete_id=aid, status="skipped")
        row.manual, row.status, row.activity_id = True, "skipped", None
        s.add(row)


def push(s: Session, cal: GoogleCalendar) -> int:
    """Termine anlegen, aktualisieren und entfernen. Liefert die Anzahl der Änderungen."""
    athletes = s.scalars(select(Athlete).order_by(Athlete.id)).all()
    sessions = _synced_sessions(s)
    active_ids = {x.id for x in sessions}
    targets = {
        (t.session_id, t.athlete_id): t
        for t in s.scalars(select(SessionTarget).where(SessionTarget.session_id.in_(active_ids))).all()
    }
    n = 0
    for x in sorted(sessions, key=lambda x: x.date):
        if x.gcal_removed:
            continue
        body = event_body(x, athletes, targets)
        h = _hash(body)
        if x.gcal_event_id and x.gcal_hash == h:
            continue
        # Immer denselben Termin aktualisieren; neu anlegen nur, wenn es keinen gibt
        ev = cal.update(x.gcal_event_id, body) if x.gcal_event_id else None
        if ev is None:
            existing = cal.find(x.id)
            ev = cal.update(existing["id"], body) if existing else None
        if ev is None:
            ev = cal.insert(body)
        x.gcal_event_id, x.gcal_hash, x.gcal_date = ev["id"], h, x.date
        s.commit()
        n += 1

    # Termine von Einheiten, die nicht mehr zum bestätigten Plan gehören
    stale = s.scalars(select(TrainingSession).where(TrainingSession.gcal_event_id.is_not(None))).all()
    for x in stale:
        if x.id not in active_ids:
            cal.delete(x.gcal_event_id)
            x.gcal_event_id, x.gcal_hash, x.gcal_date = None, None, None
            s.commit()
            n += 1
    return n


_lock = threading.Lock()


def sync(engine: Engine, calendar_factory=default_calendar, today: date | None = None) -> bool:
    """Erst Kalender -> App, dann App -> Kalender. False, wenn nicht konfiguriert oder schon laufend."""
    if not is_configured() or not _lock.acquire(blocking=False):
        return False
    try:
        with Session(engine) as s:
            try:
                cal = calendar_factory()
                if pull(s, cal, today or date.today()):
                    from .results import recompute

                    recompute(s)
                n = push(s, cal)
                _set_kv(s, "gcal_last_error", None)
                log.info("Kalender abgeglichen, %s Änderungen", n)
            except (CalendarError, httpx.HTTPError, OSError, ValueError) as e:
                s.rollback()
                log.warning("Kalender-Abgleich fehlgeschlagen: %s", e)
                _set_kv(s, "gcal_last_error", str(e))
            _set_kv(s, "gcal_last_sync", datetime.now(UTC).isoformat())
            s.commit()
        return True
    finally:
        _lock.release()


def sync_in_background(engine: Engine) -> None:
    threading.Thread(target=sync, args=(engine,), daemon=True).start()


def status(s: Session) -> dict:
    sessions = _synced_sessions(s)
    return {
        "configured": is_configured(),
        "calendar_id_set": bool(settings.google_calendar_id),
        "service_account_email": service_account_email(),
        "events": sum(1 for x in sessions if x.gcal_event_id),
        "sessions": len(sessions),
        "last_sync": _kv(s, "gcal_last_sync"),
        "last_error": _kv(s, "gcal_last_error"),
    }
