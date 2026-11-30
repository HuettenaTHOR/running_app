from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import Session, select

from .. import strava
from ..analysis import zone_seconds
from ..config import settings
from ..db import engine, get_session
from ..models import Activity, Athlete, SessionResult, StravaSync, StravaToken, TrainingSession

router = APIRouter(prefix="/api")
SessionDep = Depends(get_session)


def get_client_factory():
    return strava.default_client


def run_sync(client_factory) -> None:
    strava.sync_all(engine, client_factory)


# --- Status / Verbindung ------------------------------------------------------


class StravaStatus(BaseModel):
    athlete_id: int
    configured: bool  # Client-ID/Secret in .env vorhanden
    connected: bool
    activities: int
    pending_details: int
    last_sync_at: datetime | None
    last_error: str | None
    syncing: bool


@router.get("/strava/status", response_model=list[StravaStatus])
def status(s: Session = SessionDep):
    out = []
    for a in s.scalars(select(Athlete).order_by(Athlete.id)).all():
        sync = s.get(StravaSync, a.id)
        counts = s.execute(
            select(func.count(), func.sum(Activity.details_fetched == False))  # noqa: E712
            .where(Activity.athlete_id == a.id)
        ).one()
        out.append(
            StravaStatus(
                athlete_id=a.id,
                configured=settings.strava_credentials(a.slug) is not None,
                connected=s.get(StravaToken, a.id) is not None,
                activities=counts[0],
                pending_details=counts[1] or 0,
                last_sync_at=sync.last_sync_at if sync else None,
                last_error=sync.last_error if sync else None,
                syncing=strava.is_syncing(),
            )
        )
    return out


@router.get("/strava/{slug}/connect")
def connect(slug: str):
    url = strava.authorize_url(slug)
    if not url:
        raise HTTPException(400, "Keine Strava-Zugangsdaten für dieses Profil in .env")
    return RedirectResponse(url)


@router.get("/strava/callback")
def callback(
    background: BackgroundTasks,
    state: str,
    code: str | None = None,
    scope: str = "",
    error: str | None = None,
    s: Session = SessionDep,
    client_factory=Depends(get_client_factory),
):
    athlete = s.scalars(select(Athlete).where(Athlete.slug == state)).first()
    if not athlete:
        raise HTTPException(400, "Unbekanntes Profil")
    if error or not code:
        return RedirectResponse("/#/einstellungen?strava=abgebrochen")
    if strava.REQUIRED_SCOPE not in scope.split(","):
        return RedirectResponse("/#/einstellungen?strava=rechte")
    strava.complete_oauth(s, client_factory(), athlete, code)
    background.add_task(run_sync, client_factory)
    return RedirectResponse("/#/einstellungen?strava=ok")


@router.post("/strava/sync")
def sync(background: BackgroundTasks, client_factory=Depends(get_client_factory)):
    if strava.is_syncing():
        return {"started": False}
    background.add_task(run_sync, client_factory)
    return {"started": True}


# --- Aktivitäten -------------------------------------------------------------


class ActivityOut(BaseModel):
    id: int
    name: str
    sport_type: str
    start_date_local: datetime
    distance_m: float
    moving_time_s: int
    elevation_gain_m: float
    average_hr: float | None
    is_run: bool
    zone_seconds: list[int] | None
    session_title: str | None  # zugeordnete Einheit; None bei Läufen = Extra


@router.get("/activities", response_model=list[ActivityOut])
def list_activities(
    athlete_id: int,
    before: datetime | None = None,
    limit: int = Query(50, le=200),
    s: Session = SessionDep,
):
    athlete = s.get(Athlete, athlete_id)
    if not athlete:
        raise HTTPException(404)
    q = select(Activity).where(Activity.athlete_id == athlete_id)
    if before:
        q = q.where(Activity.start_date_local < before)
    acts = s.scalars(q.order_by(Activity.start_date_local.desc()).limit(limit)).all()
    titles = dict(
        s.execute(
            select(SessionResult.activity_id, TrainingSession.title)
            .join(TrainingSession, TrainingSession.id == SessionResult.session_id)
            .where(SessionResult.activity_id.in_([a.id for a in acts]))
        ).all()
    )
    return [
        ActivityOut(
            **a.model_dump(include=set(ActivityOut.model_fields) - {"is_run", "zone_seconds", "session_title"}),
            session_title=titles.get(a.id),
            is_run=a.sport_type in strava.RUN_TYPES,
            zone_seconds=zone_seconds(strava.unpack_streams(a.streams), athlete.hr_zone_bounds),
        )
        for a in acts
    ]
