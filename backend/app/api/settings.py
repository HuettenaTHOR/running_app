from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, delete, select

from .. import gcal, results
from ..db import engine
from ..db import get_session
from ..models import Athlete, AvailabilitySlot, Goal, Preferences

router = APIRouter(prefix="/api")
SessionDep = Depends(get_session)


@router.get("/health")
def health():
    return {"ok": True}


# --- Athleten -------------------------------------------------------------


class AthleteUpdate(BaseModel):
    name: str | None = None
    constraints_text: str | None = None
    hr_zone_bounds: list[int] | None = None

    @field_validator("hr_zone_bounds")
    @classmethod
    def _zones(cls, v):
        if v is not None and (len(v) != 4 or v != sorted(set(v))):
            raise ValueError("4 aufsteigende Obergrenzen (Zone 1-4) erwartet")
        return v


@router.get("/athletes", response_model=list[Athlete])
def list_athletes(s: Session = SessionDep):
    return s.scalars(select(Athlete).order_by(Athlete.id)).all()


@router.patch("/athletes/{athlete_id}", response_model=Athlete)
def update_athlete(athlete_id: int, body: AthleteUpdate, s: Session = SessionDep):
    a = s.get(Athlete, athlete_id)
    if not a:
        raise HTTPException(404)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(a, k, v)
    s.commit()
    if "hr_zone_bounds" in body.model_fields_set:
        results.recompute(s)
        gcal.sync_in_background(engine)  # HF-Bereiche in den Terminen aktualisieren
    s.refresh(a)
    return a


# --- Ziel -----------------------------------------------------------------


class GoalIn(BaseModel):
    name: str = Field(min_length=1)
    race_date: date
    distance_m: int = Field(gt=0)
    target_time_s: int = Field(gt=0)


def _active_goal(s: Session) -> Goal | None:
    return s.scalars(select(Goal).where(Goal.is_active)).first()


@router.get("/goal", response_model=Goal | None)
def get_goal(s: Session = SessionDep):
    return _active_goal(s)


@router.put("/goal", response_model=Goal)
def put_goal(body: GoalIn, s: Session = SessionDep):
    g = _active_goal(s) or Goal(**body.model_dump())
    for k, v in body.model_dump().items():
        setattr(g, k, v)
    s.add(g)
    s.commit()
    s.refresh(g)
    return g


# --- Verfügbarkeit --------------------------------------------------------


class SlotIn(BaseModel):
    weekday: int = Field(ge=0, le=6)
    is_long_run: bool = False
    athlete_id: int | None = None


@router.get("/availability", response_model=list[AvailabilitySlot])
def get_availability(s: Session = SessionDep):
    q = select(AvailabilitySlot).order_by(AvailabilitySlot.weekday, AvailabilitySlot.athlete_id)
    return s.scalars(q).all()


@router.put("/availability", response_model=list[AvailabilitySlot])
def put_availability(body: list[SlotIn], s: Session = SessionDep):
    if sum(1 for x in body if x.is_long_run and x.athlete_id is None) > 1:
        raise HTTPException(422, "Nur ein gemeinsamer langer Lauf pro Woche")
    if len({(x.weekday, x.athlete_id) for x in body}) < len(body):
        raise HTTPException(422, "Jeder Tag nur einmal pro Person bzw. gemeinsam")
    s.execute(delete(AvailabilitySlot))
    for x in body:
        s.add(AvailabilitySlot(**x.model_dump()))
    s.commit()
    return get_availability(s)


# --- Präferenzen ----------------------------------------------------------


class PreferencesIn(BaseModel):
    runs_per_week: int = Field(ge=1, le=7)
    zone_time_threshold_pct: int = Field(ge=0, le=100)
    distance_threshold_pct: int = Field(ge=0, le=100)


@router.get("/preferences", response_model=Preferences)
def get_preferences(s: Session = SessionDep):
    return s.get(Preferences, 1)


@router.put("/preferences", response_model=Preferences)
def put_preferences(body: PreferencesIn, s: Session = SessionDep):
    p = s.get(Preferences, 1)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    s.commit()
    results.recompute(s)
    s.refresh(p)
    return p
