from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from .. import planner
from ..analysis import hr_range
from ..db import engine, get_session
from ..models import Athlete, Block, MacroPlan, SessionTarget, TrainingSession

router = APIRouter(prefix="/api/plan")
SessionDep = Depends(get_session)


def get_llm():
    return planner.call_claude


class TargetView(BaseModel):
    athlete_id: int
    hr_min: int | None
    hr_max: int | None
    pace_fast_s_km: int | None
    pace_slow_s_km: int | None
    note: str


class SessionView(BaseModel):
    id: int
    date: date
    time: str
    kind: str
    title: str
    description: str
    distance_km: float | None
    duration_min: int | None
    hr_zone: int | None
    steps: list[dict]
    is_test: bool
    athlete_id: int | None
    targets: list[TargetView]


class BlockView(BaseModel):
    id: int
    idx: int
    name: str
    start_date: date
    end_date: date
    focus: str
    objectives: list[str]
    weekly_km_start: float | None
    weekly_km_end: float | None
    status: str
    plan_notes: str | None
    sessions: list[SessionView]


class MacroView(BaseModel):
    id: int
    created_at: datetime
    summary: str


class PlanView(BaseModel):
    macro: MacroView | None
    blocks: list[BlockView]
    job: dict


def _session_view(x: TrainingSession, athletes: list[Athlete], targets: dict) -> SessionView:
    views = []
    for a in athletes:
        if x.athlete_id is not None and x.athlete_id != a.id:
            continue
        rng = hr_range(x.hr_zone, a.hr_zone_bounds) if x.hr_zone else None
        t = targets.get((x.id, a.id))
        views.append(
            TargetView(
                athlete_id=a.id,
                hr_min=rng[0] if rng else None,
                hr_max=rng[1] if rng else None,
                pace_fast_s_km=t.pace_min_s_km if t else None,
                pace_slow_s_km=t.pace_max_s_km if t else None,
                note=t.note if t else "",
            )
        )
    return SessionView(**x.model_dump(exclude={"block_id"}), targets=views)


@router.get("", response_model=PlanView)
def get_plan(s: Session = SessionDep):
    macro = s.scalars(select(MacroPlan).where(MacroPlan.is_current)).first()
    if not macro:
        return PlanView(macro=None, blocks=[], job=planner.job.snapshot())
    athletes = s.scalars(select(Athlete).order_by(Athlete.id)).all()
    blocks = s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all()
    block_ids = [b.id for b in blocks]
    sessions = s.scalars(
        select(TrainingSession)
        .where(TrainingSession.block_id.in_(block_ids))
        .order_by(TrainingSession.date, TrainingSession.time)
    ).all()
    targets = {
        (t.session_id, t.athlete_id): t
        for t in s.scalars(select(SessionTarget).where(SessionTarget.session_id.in_([x.id for x in sessions]))).all()
    }
    by_block: dict[int, list[SessionView]] = {b: [] for b in block_ids}
    for x in sessions:
        by_block[x.block_id].append(_session_view(x, athletes, targets))
    return PlanView(
        macro=MacroView(id=macro.id, created_at=macro.created_at, summary=macro.summary),
        blocks=[BlockView(**b.model_dump(exclude={"macro_plan_id", "planned_at"}), sessions=by_block[b.id]) for b in blocks],
        job=planner.job.snapshot(),
    )


class GenerateIn(BaseModel):
    feedback: str | None = None


def _started(ok: bool):
    if not ok:
        raise HTTPException(409, "Es läuft bereits eine Planung")
    return planner.job.snapshot()


@router.post("/macro")
def create_macro(body: GenerateIn, llm=Depends(get_llm)):
    return _started(planner.start_job("Erstelle Makroplan", planner.macro_job(engine, body.feedback, llm)))


@router.post("/blocks/{block_id}/generate")
def generate_block(block_id: int, body: GenerateIn, s: Session = SessionDep, llm=Depends(get_llm)):
    block = s.get(Block, block_id)
    if not block:
        raise HTTPException(404)
    if block.status == "active":
        raise HTTPException(409, "Aktive Blöcke werden über den Chat angepasst")
    label = f"Plane Block {block.idx + 1}"
    return _started(planner.start_job(label, planner.block_job(engine, block_id, body.feedback, llm)))


@router.post("/blocks/{block_id}/confirm", response_model=BlockView)
def confirm_block(block_id: int, s: Session = SessionDep):
    block = s.get(Block, block_id)
    if not block:
        raise HTTPException(404)
    if block.status != "draft":
        raise HTTPException(409, "Nur geplante Entwürfe können bestätigt werden")
    block.status = "active"
    s.commit()
    return next(b for b in get_plan(s).blocks if b.id == block_id)
