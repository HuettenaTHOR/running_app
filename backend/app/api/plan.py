from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from .. import gcal, planner, results
from ..analysis import hr_range
from ..db import engine, get_session
from ..models import Activity, Athlete, Block, MacroPlan, SessionResult, SessionTarget, TrainingSession

router = APIRouter(prefix="/api/plan")
SessionDep = Depends(get_session)


def get_llm():
    return planner.call_claude


class ResultView(BaseModel):
    status: str  # planned | done | partial | missed | skipped
    manual: bool = False
    activity_id: int | None = None
    distance_km: float | None = None
    moving_time_s: int | None = None
    average_hr: float | None = None
    volume_pct: int | None = None
    quality_pct: int | None = None
    quality_label: str | None = None


class TargetView(BaseModel):
    athlete_id: int
    hr_min: int | None
    hr_max: int | None
    pace_fast_s_km: int | None
    pace_slow_s_km: int | None
    note: str
    result: ResultView


class SessionView(BaseModel):
    id: int
    date: date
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


class BlockStats(BaseModel):
    athlete_id: int
    due: int  # Einheiten bis heute
    done: int
    partial: int
    missed: int
    skipped: int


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
    stats: list[BlockStats]


class MacroView(BaseModel):
    id: int
    created_at: datetime
    summary: str


class PlanView(BaseModel):
    macro: MacroView | None
    blocks: list[BlockView]
    job: dict


def _result_view(x: TrainingSession, row: SessionResult | None, acts: dict[int, Activity], today: date) -> ResultView:
    status = results.status_for(x, row, today)
    if not row:
        return ResultView(status=status)
    a = acts.get(row.activity_id) if row.activity_id else None
    return ResultView(
        status=status,
        manual=row.manual,
        activity_id=row.activity_id,
        distance_km=round(a.distance_m / 1000, 2) if a else None,
        moving_time_s=a.moving_time_s if a else None,
        average_hr=a.average_hr if a else None,
        volume_pct=row.volume_pct,
        quality_pct=row.quality_pct,
        quality_label=row.quality_label,
    )


def _session_view(
    x: TrainingSession, athletes: list[Athlete], targets: dict, rows: dict, acts: dict, today: date
) -> SessionView:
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
                result=_result_view(x, rows.get((x.id, a.id)), acts, today),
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
        .order_by(TrainingSession.date, TrainingSession.id)
    ).all()
    targets = {
        (t.session_id, t.athlete_id): t
        for t in s.scalars(select(SessionTarget).where(SessionTarget.session_id.in_([x.id for x in sessions]))).all()
    }
    session_ids = [x.id for x in sessions]
    rows = {
        (r.session_id, r.athlete_id): r
        for r in s.scalars(select(SessionResult).where(SessionResult.session_id.in_(session_ids))).all()
    }
    act_ids = [r.activity_id for r in rows.values() if r.activity_id]
    acts = {a.id: a for a in s.scalars(select(Activity).where(Activity.id.in_(act_ids))).all()}
    today = date.today()

    by_block: dict[int, list[SessionView]] = {b: [] for b in block_ids}
    for x in sessions:
        by_block[x.block_id].append(_session_view(x, athletes, targets, rows, acts, today))

    def stats(b: Block) -> list[BlockStats]:
        out = []
        for a in athletes:
            st = [t.result.status for v in by_block[b.id] for t in v.targets if t.athlete_id == a.id]
            st = [x for x in st if x != "planned"] if b.status == "active" else []
            out.append(
                BlockStats(
                    athlete_id=a.id,
                    due=len(st),
                    done=st.count("done"),
                    partial=st.count("partial"),
                    missed=st.count("missed"),
                    skipped=st.count("skipped"),
                )
            )
        return out

    return PlanView(
        macro=MacroView(id=macro.id, created_at=macro.created_at, summary=macro.summary),
        blocks=[
            BlockView(**b.model_dump(exclude={"macro_plan_id", "planned_at"}), sessions=by_block[b.id], stats=stats(b))
            for b in blocks
        ],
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
    results.recompute(s)
    gcal.sync_in_background(engine)
    return next(b for b in get_plan(s).blocks if b.id == block_id)


class MoveIn(BaseModel):
    date: date


@router.patch("/sessions/{session_id}")
def move_session(session_id: int, body: MoveIn, s: Session = SessionDep):
    """Einheit auf einen anderen Tag im selben Block verschieben."""
    x = s.get(TrainingSession, session_id)
    if not x:
        raise HTTPException(404)
    block = s.get(Block, x.block_id)
    if not block.start_date <= body.date <= block.end_date:
        raise HTTPException(
            400, f"Nur innerhalb des Blocks möglich ({block.start_date:%d.%m.} – {block.end_date:%d.%m.})"
        )
    x.date = body.date
    s.commit()
    results.recompute(s)
    gcal.sync_in_background(engine)
    return {"ok": True}


# --- Soll/Ist ---------------------------------------------------------------


class ManualResultIn(BaseModel):
    activity_id: int | None = None
    skipped: bool = False


def _check_session(s: Session, session_id: int, athlete_id: int) -> TrainingSession:
    x = s.get(TrainingSession, session_id)
    if not x or not s.get(Athlete, athlete_id):
        raise HTTPException(404)
    if x.athlete_id is not None and x.athlete_id != athlete_id:
        raise HTTPException(400, "Solo-Einheit einer anderen Person")
    return x


@router.put("/sessions/{session_id}/results/{athlete_id}")
def set_result(session_id: int, athlete_id: int, body: ManualResultIn, s: Session = SessionDep):
    _check_session(s, session_id, athlete_id)
    if not body.skipped:
        act = s.get(Activity, body.activity_id) if body.activity_id else None
        if not act or act.athlete_id != athlete_id:
            raise HTTPException(400, "Aktivität gehört nicht zu dieser Person")
    results.set_manual(s, session_id, athlete_id, body.activity_id, body.skipped)
    return {"ok": True}


@router.delete("/sessions/{session_id}/results/{athlete_id}")
def reset_result(session_id: int, athlete_id: int, s: Session = SessionDep):
    _check_session(s, session_id, athlete_id)
    results.reset_manual(s, session_id, athlete_id)
    return {"ok": True}


class CandidateView(BaseModel):
    id: int
    name: str
    start_date_local: datetime
    distance_km: float
    moving_time_s: int


@router.get("/sessions/{session_id}/candidates/{athlete_id}", response_model=list[CandidateView])
def get_candidates(session_id: int, athlete_id: int, s: Session = SessionDep):
    x = _check_session(s, session_id, athlete_id)
    return [
        CandidateView(
            id=a.id,
            name=a.name,
            start_date_local=a.start_date_local,
            distance_km=round(a.distance_m / 1000, 2),
            moving_time_s=a.moving_time_s,
        )
        for a in results.candidates(s, x, athlete_id)
    ]


class WeekSummary(BaseModel):
    athlete_id: int
    week_start: date
    planned_km: float
    run_km: float  # alle Läufe der Woche
    extra_km: float  # Läufe ohne zugeordnete Einheit
    other_hours: float  # andere Sportarten


@router.get("/week", response_model=list[WeekSummary])
def week_summary(day: date | None = None, s: Session = SessionDep):
    day = day or date.today()
    start = day - timedelta(days=day.weekday())
    end = start + timedelta(days=7)
    sessions = [x for x in results._active_sessions(s, end) if start <= x.date < end]
    matched = {r.activity_id for r in s.scalars(select(SessionResult)).all() if r.activity_id}
    out = []
    for a in s.scalars(select(Athlete).order_by(Athlete.id)).all():
        acts = s.scalars(
            select(Activity).where(
                Activity.athlete_id == a.id,
                Activity.start_date_local >= datetime.combine(start, datetime.min.time()),
                Activity.start_date_local < datetime.combine(end, datetime.min.time()),
            )
        ).all()
        runs = [x for x in acts if x.sport_type in results.RUN_TYPES]
        out.append(
            WeekSummary(
                athlete_id=a.id,
                week_start=start,
                planned_km=round(sum(x.distance_km or 0 for x in sessions if results._participates(x, a.id)), 1),
                run_km=round(sum(x.distance_m for x in runs) / 1000, 1),
                extra_km=round(sum(x.distance_m for x in runs if x.id not in matched) / 1000, 1),
                other_hours=round(sum(x.moving_time_s for x in acts if x.sport_type not in results.RUN_TYPES) / 3600, 1),
            )
        )
    return out
