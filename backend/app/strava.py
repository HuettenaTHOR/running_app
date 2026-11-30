"""Strava-API: OAuth, Token-Refresh und Synchronisation der Aktivitäten."""

import json
import logging
import threading
import time
import zlib
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from .analysis import RUN_TYPES
from .config import settings
from .models import Activity, Athlete, StravaSync, StravaToken

log = logging.getLogger(__name__)

AUTH_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"
API_URL = "https://www.strava.com/api/v3"
SCOPES = "read,activity:read_all,profile:read_all"
REQUIRED_SCOPE = "activity:read_all"

BACKFILL_DAYS = 183  # ~6 Monate
# Strava: 100 Lese-Requests pro 15 min und App. Der Job läuft alle 15 min
# und lässt etwas Luft für manuelle Syncs.
REQUEST_BUDGET = 80
STREAM_KEYS = "time,heartrate,velocity_smooth,moving,distance"


class RateLimited(Exception):
    pass


class MissingCredentials(Exception):
    pass


class StravaClient:
    def __init__(self, http: httpx.Client, budget: int = REQUEST_BUDGET):
        self.http = http
        self.budget = budget
        self.used = 0

    def _token_request(self, data: dict) -> dict:
        r = self.http.post(TOKEN_URL, data=data)
        r.raise_for_status()
        return r.json()

    def exchange_code(self, client_id: str, secret: str, code: str) -> dict:
        return self._token_request(
            {"client_id": client_id, "client_secret": secret, "code": code, "grant_type": "authorization_code"}
        )

    def refresh(self, client_id: str, secret: str, refresh_token: str) -> dict:
        return self._token_request(
            {
                "client_id": client_id,
                "client_secret": secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        )

    def remaining(self) -> int:
        return self.budget - self.used

    def get(self, token: str, path: str, params: dict | None = None):
        if self.used >= self.budget:
            raise RateLimited("Request-Budget für diesen Durchlauf aufgebraucht")
        self.used += 1
        r = self.http.get(f"{API_URL}{path}", params=params, headers={"Authorization": f"Bearer {token}"})
        if r.status_code == 429:
            raise RateLimited("Strava-Rate-Limit erreicht")
        r.raise_for_status()
        return r.json()


def default_client() -> StravaClient:
    return StravaClient(httpx.Client(timeout=30))


# --- Hilfen -----------------------------------------------------------------


def authorize_url(slug: str) -> str | None:
    creds = settings.strava_credentials(slug)
    if not creds:
        return None
    params = httpx.QueryParams(
        client_id=creds[0],
        redirect_uri=f"{settings.public_base_url}/api/strava/callback",
        response_type="code",
        approval_prompt="auto",
        scope=SCOPES,
        state=slug,
    )
    return f"{AUTH_URL}?{params}"


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _parse_local(value: str) -> datetime:
    # Strava hängt auch an die Ortszeit ein "Z" an, das ist dort bedeutungslos
    return datetime.fromisoformat(value.removesuffix("Z")).replace(tzinfo=None)


def pack_streams(streams: dict) -> bytes:
    return zlib.compress(json.dumps(streams, separators=(",", ":")).encode())


def unpack_streams(blob: bytes | None) -> dict | None:
    return json.loads(zlib.decompress(blob)) if blob else None


def zone_bounds_from_strava(zones: dict) -> list[int] | None:
    hr = (zones.get("heart_rate") or {}).get("zones") or []
    bounds = [z["max"] for z in hr[:4]]
    return bounds if len(bounds) == 4 and bounds == sorted(set(bounds)) and bounds[0] > 0 else None


# --- OAuth-Abschluss ----------------------------------------------------------


def complete_oauth(s: Session, client: StravaClient, athlete: Athlete, code: str) -> None:
    creds = settings.strava_credentials(athlete.slug)
    if not creds:
        raise ValueError("Keine Strava-Zugangsdaten für dieses Profil")
    data = client.exchange_code(*creds, code)
    tok = s.get(StravaToken, athlete.id) or StravaToken(athlete_id=athlete.id, access_token="", refresh_token="", expires_at=0)
    tok.access_token = data["access_token"]
    tok.refresh_token = data["refresh_token"]
    tok.expires_at = data["expires_at"]
    s.add(tok)
    athlete.strava_athlete_id = data.get("athlete", {}).get("id")

    if athlete.hr_zone_bounds is None:
        try:
            athlete.hr_zone_bounds = zone_bounds_from_strava(client.get(tok.access_token, "/athlete/zones"))
        except httpx.HTTPError as e:
            log.warning("HF-Zonen konnten nicht geladen werden: %s", e)
    s.add(athlete)
    s.commit()


# --- Synchronisation ----------------------------------------------------------


def _valid_token(s: Session, client: StravaClient, athlete: Athlete) -> str | None:
    tok = s.get(StravaToken, athlete.id)
    if not tok:
        return None
    if tok.expires_at < time.time() + 300:
        creds = settings.strava_credentials(athlete.slug)
        if not creds:
            return None
        data = client.refresh(*creds, tok.refresh_token)
        tok.access_token = data["access_token"]
        tok.refresh_token = data["refresh_token"]
        tok.expires_at = data["expires_at"]
        s.commit()
    return tok.access_token


def _upsert_summary(s: Session, athlete_id: int, a: dict) -> None:
    sport_type = a.get("sport_type") or a.get("type", "")
    start_date, start_local = _parse_utc(a["start_date"]), _parse_local(a["start_date_local"])
    act = s.get(Activity, a["id"])
    if act is None:
        act = Activity(
            id=a["id"],
            athlete_id=athlete_id,
            name="",
            sport_type=sport_type,
            start_date=start_date,
            start_date_local=start_local,
            details_fetched=sport_type not in RUN_TYPES,
        )
    act.name = a.get("name", "")
    act.sport_type = sport_type
    act.start_date = start_date
    act.start_date_local = start_local
    act.distance_m = a.get("distance", 0)
    act.moving_time_s = a.get("moving_time", 0)
    act.elapsed_time_s = a.get("elapsed_time", 0)
    act.elevation_gain_m = a.get("total_elevation_gain", 0)
    act.has_heartrate = bool(a.get("has_heartrate"))
    act.average_hr = a.get("average_heartrate")
    act.max_hr = a.get("max_heartrate")
    s.add(act)


def _fetch_new_activities(s: Session, client: StravaClient, token: str, athlete: Athlete) -> int:
    latest = s.scalars(select(func.max(Activity.start_date)).where(Activity.athlete_id == athlete.id)).first()
    after = latest.replace(tzinfo=UTC) if latest else datetime.now(UTC) - timedelta(days=BACKFILL_DAYS)
    count, page = 0, 1
    while True:
        batch = client.get(
            token, "/athlete/activities", {"after": int(after.timestamp()), "per_page": 100, "page": page}
        )
        for a in batch:
            _upsert_summary(s, athlete.id, a)
        s.commit()
        count += len(batch)
        if len(batch) < 100:
            return count
        page += 1


def _fetch_details(s: Session, client: StravaClient, token: str, athlete: Athlete) -> None:
    pending = s.scalars(
        select(Activity)
        .where(Activity.athlete_id == athlete.id, Activity.details_fetched == False)  # noqa: E712
        .order_by(Activity.start_date.desc())
    ).all()
    for act in pending:
        if client.remaining() < 2:
            return
        detail = client.get(token, f"/activities/{act.id}")
        act.best_efforts = [
            {"name": e["name"], "distance": e["distance"], "elapsed_time": e["elapsed_time"]}
            for e in detail.get("best_efforts") or []
        ]
        raw = client.get(token, f"/activities/{act.id}/streams", {"keys": STREAM_KEYS, "key_by_type": "true"})
        act.streams = pack_streams({k: v["data"] for k, v in raw.items()})
        act.details_fetched = True
        s.commit()


def sync_athlete(s: Session, client: StravaClient, athlete: Athlete) -> None:
    state = s.get(StravaSync, athlete.id) or StravaSync(athlete_id=athlete.id)
    try:
        token = _valid_token(s, client, athlete)
        if not token:
            raise MissingCredentials("Keine Strava-Zugangsdaten für dieses Profil in .env")
        _fetch_new_activities(s, client, token, athlete)
        _fetch_details(s, client, token, athlete)
        state.last_error = None
    except RateLimited as e:
        state.last_error = f"{e} – wird beim nächsten Durchlauf fortgesetzt"
    except MissingCredentials as e:
        state.last_error = str(e)
    except httpx.HTTPError as e:
        log.exception("Strava-Sync für %s fehlgeschlagen", athlete.slug)
        state.last_error = f"Strava-Fehler: {e}"
    s.rollback()  # offene, nicht committete Änderungen verwerfen
    state.last_sync_at = datetime.now(UTC)
    s.merge(state)
    s.commit()


_lock = threading.Lock()


def is_syncing() -> bool:
    return _lock.locked()


def sync_all(engine: Engine, client_factory=default_client) -> bool:
    """Synchronisiert alle verbundenen Profile. False, wenn bereits ein Sync läuft."""
    if not _lock.acquire(blocking=False):
        return False
    try:
        # Ein Client (und damit ein Request-Budget) pro Strava-App: teilen sich zwei
        # Profile eine App, teilen sie sich auch deren Rate-Limit.
        clients: dict[str, StravaClient] = {}
        with Session(engine) as s:
            for athlete in s.scalars(select(Athlete).order_by(Athlete.id)).all():
                if s.get(StravaToken, athlete.id):
                    creds = settings.strava_credentials(athlete.slug)
                    key = creds[0] if creds else athlete.slug
                    if key not in clients:
                        clients[key] = client_factory()
                    sync_athlete(s, clients[key], athlete)
            from .results import recompute

            recompute(s)
        return True
    finally:
        _lock.release()
