"""KI-Planung: Makroplan (Blöcke bis zum Wettkampf) und Blockplan (konkrete Einheiten)."""

import json
import logging
import re
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Literal, TypeVar

import anthropic
from pydantic import BaseModel
from sqlalchemy.engine import Engine
from sqlmodel import Session, delete, select

from .analysis import athlete_summary
from .config import settings
from .models import (
    Athlete,
    AvailabilitySlot,
    Block,
    Goal,
    MacroPlan,
    Preferences,
    SessionTarget,
    TrainingSession,
)

log = logging.getLogger(__name__)

MODEL = "claude-opus-5-5"
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
PACE_RE = re.compile(r"^(\d{1,2}):([0-5]\d)$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class PlanningError(Exception):
    pass


# --- Ausgabeformate ---------------------------------------------------------


class MacroBlockOut(BaseModel):
    name: str
    start_date: date
    end_date: date
    focus: str
    objectives: list[str]
    weekly_km_start: float
    weekly_km_end: float


class MacroPlanOut(BaseModel):
    summary: str
    blocks: list[MacroBlockOut]


class StepOut(BaseModel):
    label: str
    duration_min: float | None
    distance_km: float | None
    hr_zone: int | None


class TargetOut(BaseModel):
    athlete: str  # Slug
    pace_fast: str | None  # "m:ss" pro km
    pace_slow: str | None
    note: str


class SessionOut(BaseModel):
    date: date
    time: str
    kind: Literal["easy", "long", "intervals", "tempo", "recovery", "strides", "test", "race"]
    title: str
    description: str
    distance_km: float | None
    duration_min: int | None
    hr_zone: int | None
    steps: list[StepOut]
    is_test: bool
    solo_athlete: str | None
    targets: list[TargetOut]


class BlockPlanOut(BaseModel):
    notes: str
    sessions: list[SessionOut]


# --- Prompts ----------------------------------------------------------------

SYSTEM = """Du bist ein erfahrener Lauftrainer. Du planst das Training für zwei Freizeitläufer, die gemeinsam trainieren und denselben Wettkampf mit derselben Zielzeit zusammen laufen wollen.

Grundsätze:
- Gemeinsames Laufen hat Vorrang. Gemeinsame Einheiten haben für beide dieselbe Struktur; Zielwerte (HF-Zone, Pace) gelten pro Person. Das gemeinsame Tempo richtet sich bei lockeren Läufen nach der Person, die es schwerer hat.
- Ist eine Person deutlich fitter, bekommt sie optionale Solo-Zusätze (z. B. Auslaufen, eine zusätzliche lockere Einheit), statt das gemeinsame Training zu verschärfen.
- Etwa 80 % der Laufzeit locker (Zone 1-2). Intensität gezielt und sparsam.
- Wochenumfang steigt um höchstens etwa 10 % pro Woche. Alle 3-4 Wochen eine Entlastungswoche mit 25-35 % weniger Umfang. Vor dem Wettkampf 2 Wochen Tapering.
- Andere Sportarten (Rad, Rolle, Handball, Kraft) sind zusätzliche Belastung, kein Laufumfang. Harte Laufeinheiten nicht direkt nach belastenden Terminen.
- Angegebene Einschränkungen und feste Termine der Personen sind verbindlich.
- Fehlen für eine Person Daten (keine Strava-Daten, keine HF-Zonen), plane für sie konservativ und sag das.
- Die HF-Zonen stammen teils aus Strava-Standardwerten und können grob sein. Pace-Angaben müssen zu den tatsächlichen Daten passen.

Schreibstil: Deutsch, sachlich, knapp. Keine Floskeln, keine Emojis, keine Motivationssprüche."""


def _macro_prompt(ctx: dict, start: date, kept: list[Block], feedback: str | None) -> str:
    race = ctx["goal"]["race_date"]
    parts = [
        "Kontext (JSON):",
        json.dumps(ctx, ensure_ascii=False, indent=1),
        "",
    ]
    if kept:
        done = [
            {"name": b.name, "start": b.start_date.isoformat(), "end": b.end_date.isoformat(), "focus": b.focus}
            for b in kept
        ]
        parts += [
            "Bereits bestätigte Blöcke, die unverändert bleiben (JSON):",
            json.dumps(done, ensure_ascii=False),
            "Der neue Plan schließt direkt daran an; das Ziel kann sich seitdem geändert haben.",
            "",
        ]
    parts += [
        f"Aufgabe: Erstelle den Makroplan vom {start.isoformat()} bis zum Wettkampftag {race}.",
        "- Teile den Zeitraum lückenlos in aufeinanderfolgende Blöcke, meist 4-6 Wochen. Blöcke beginnen montags und enden sonntags; der erste beginnt am Startdatum, der letzte endet am Wettkampftag.",
        "- Pro Block: kurzer Name, Fokus in einem Satz, 2-4 messbare Leistungsziele (z. B. 'Langer Lauf 16 km in Z2', '10-km-Test unter 58:00'), geplanter gemeinsamer Laufumfang pro Woche zu Beginn und am Ende des Blocks in km.",
        "- summary: höchstens 5 Sätze zur Gesamtstrategie und zur realistischen Einschätzung der Zielzeit für beide Personen.",
    ]
    if feedback:
        parts += ["", f"Wünsche der Läufer, bitte berücksichtigen: {feedback}"]
    return "\n".join(parts)


def _block_prompt(ctx: dict, macro: MacroPlan, blocks: list[Block], block: Block, slots: list[dict], feedback: str | None) -> str:
    is_last = block.idx == len(blocks) - 1
    overview = [
        {
            "idx": b.idx,
            "name": b.name,
            "start": b.start_date.isoformat(),
            "end": b.end_date.isoformat(),
            "focus": b.focus,
            "objectives": b.objectives,
            "weekly_km": [b.weekly_km_start, b.weekly_km_end],
            "status": b.status,
        }
        for b in blocks
    ]
    parts = [
        "Kontext (JSON):",
        json.dumps(ctx, ensure_ascii=False, indent=1),
        "",
        f"Makroplan: {macro.summary}",
        "Blöcke (JSON):",
        json.dumps(overview, ensure_ascii=False, indent=1),
        "",
        f"Aufgabe: Plane alle Einheiten für Block {block.idx + 1} '{block.name}' vom {block.start_date.isoformat()} bis {block.end_date.isoformat()}.",
        "Verfügbare Termine in diesem Zeitraum (JSON, 'who' = gemeinsam oder Slug der Person für Solo-Termine):",
        json.dumps(slots, ensure_ascii=False),
        "",
        "Regeln:",
        f"- Gemeinsame Einheiten (solo_athlete = null) nur auf gemeinsamen Terminen, {ctx['preferences']['runs_per_week']} pro Woche (in Entlastungswochen auch weniger). Der lange Lauf liegt auf dem Termin mit long_run = true.",
        "- Solo-Zusätze (solo_athlete = Slug) nur auf Solo-Terminen dieser Person und nur, wenn sie sinnvoll sind.",
        "- date und time müssen einem verfügbaren Termin entsprechen.",
        (
            "- Das ist der letzte Block: Der Wettkampf selbst ist die letzte Einheit (kind = race) am Wettkampftag."
            if is_last
            else "- In der letzten Woche des Blocks ein Testlauf (kind = test, is_test = true), z. B. 5 km oder 10 km Vollgas mit Ein- und Auslaufen, gemeinsam gestartet."
        ),
        "- hr_zone: Zielzone des Hauptteils (1-5). steps: Ablauf der Einheit (Einlaufen, Hauptteil, Auslaufen); bei Intervallen die Wiederholungen mit eigener hr_zone. Bei einfachen lockeren Läufen genügt ein Schritt.",
        "- targets: pro Person (athlete = Slug) ein Pace-Bereich im Format 'm:ss' pro km, wo Pace sinnvoll ist (Tempo, Intervalle, Test, Wettkampf); bei lockeren Läufen nur, wenn hilfreich. Paces individuell aus den Daten ableiten. note: kurzer Hinweis oder leer.",
        "- Gib entweder distance_km oder duration_min für die gesamte Einheit an, möglichst beides.",
        "- description: 1-2 Sätze zum Zweck der Einheit.",
        "- notes: höchstens 4 Sätze Begründung des Blocks, inklusive Einordnung der letzten Wochen.",
    ]
    if feedback:
        parts += ["", f"Wünsche der Läufer, bitte berücksichtigen: {feedback}"]
    return "\n".join(parts)


# --- Claude-Aufruf ----------------------------------------------------------

T = TypeVar("T", bound=BaseModel)
LLM = Callable[[str, str, type[BaseModel]], tuple[BaseModel, str]]


def call_claude(system: str, user: str, output: type[T]) -> tuple[T, str]:
    if not settings.anthropic_api_key:
        raise PlanningError("ANTHROPIC_API_KEY fehlt in der .env")
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=3, timeout=900)
    try:
        with client.beta.messages.stream(
            model=MODEL,
            max_tokens=64000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "high"},
            output_format=output,
            system=system,
            messages=[{"role": "user", "content": user}],
        ) as stream:
            msg = stream.get_final_message()
    except anthropic.AuthenticationError as e:
        raise PlanningError("Claude-API-Key ungültig") from e
    except anthropic.RateLimitError as e:
        raise PlanningError("Claude-API: Rate-Limit erreicht, später erneut versuchen") from e
    except anthropic.APIStatusError as e:
        raise PlanningError(f"Claude-API-Fehler {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise PlanningError("Claude-API nicht erreichbar") from e

    u = msg.usage
    log.info("Claude %s: in=%s out=%s stop=%s id=%s", msg.model, u.input_tokens, u.output_tokens, msg.stop_reason, msg.id)
    if msg.stop_reason == "refusal":
        raise PlanningError("Claude hat die Anfrage abgelehnt")
    if msg.stop_reason == "max_tokens" or msg.parsed_output is None:
        raise PlanningError("Antwort unvollständig, bitte erneut versuchen")
    return msg.parsed_output, msg.model


# --- Kontext ----------------------------------------------------------------


def plan_start(today: date) -> date:
    """Montag der aktuellen Woche, wenn heute Montag ist, sonst der nächste Montag."""
    return today if today.weekday() == 0 else today + timedelta(days=7 - today.weekday())


def _context(s: Session, today: date) -> dict:
    goal = s.scalars(select(Goal).where(Goal.is_active)).first()
    if not goal:
        raise PlanningError("Kein Ziel gesetzt")
    slots = s.scalars(select(AvailabilitySlot).order_by(AvailabilitySlot.weekday, AvailabilitySlot.time)).all()
    if not any(x.athlete_id is None for x in slots):
        raise PlanningError("Bitte zuerst gemeinsame Trainingszeiten in den Einstellungen eintragen")
    athletes = s.scalars(select(Athlete).order_by(Athlete.id)).all()
    by_id = {a.id: a.slug for a in athletes}
    prefs = s.get(Preferences, 1)
    h, rest = divmod(goal.target_time_s, 3600)
    return {
        "today": today.isoformat(),
        "goal": {
            "name": goal.name,
            "race_date": goal.race_date.isoformat(),
            "distance_km": round(goal.distance_m / 1000, 3),
            "target_time": f"{h}:{rest // 60:02d}:{rest % 60:02d}",
            "target_pace_min_km": f"{int(goal.target_time_s / (goal.distance_m / 1000)) // 60}:{int(goal.target_time_s / (goal.distance_m / 1000)) % 60:02d}",
            "weeks_until_race": (goal.race_date - today).days // 7,
        },
        "preferences": {"runs_per_week": prefs.runs_per_week},
        "availability": [
            {
                "weekday": WEEKDAYS[x.weekday],
                "time": x.time,
                "long_run": x.is_long_run,
                "who": "gemeinsam" if x.athlete_id is None else by_id[x.athlete_id],
            }
            for x in slots
        ],
        "athletes": [athlete_summary(s, a, today) for a in athletes],
    }


def _slots_in_range(s: Session, start: date, end: date) -> list[dict]:
    slots = s.scalars(select(AvailabilitySlot)).all()
    slugs = {a.id: a.slug for a in s.scalars(select(Athlete)).all()}
    out = []
    d = start
    while d <= end:
        for x in sorted((x for x in slots if x.weekday == d.weekday()), key=lambda x: x.time):
            out.append(
                {
                    "date": d.isoformat(),
                    "weekday": WEEKDAYS[d.weekday()],
                    "time": x.time,
                    "long_run": x.is_long_run,
                    "who": "gemeinsam" if x.athlete_id is None else slugs[x.athlete_id],
                }
            )
        d += timedelta(days=1)
    return out


# --- Makroplan --------------------------------------------------------------


def _normalize_blocks(out: list[MacroBlockOut], start: date, race: date) -> list[MacroBlockOut]:
    """Lückenlose Abfolge erzwingen: Start am Planbeginn, Ende am Wettkampftag."""
    if not out:
        raise PlanningError("Makroplan enthält keine Blöcke")
    blocks = sorted(out, key=lambda b: b.start_date)
    cursor = start
    for i, b in enumerate(blocks):
        b.start_date = cursor
        if i == len(blocks) - 1:
            b.end_date = race
        if b.end_date < b.start_date + timedelta(days=6):
            raise PlanningError(f"Block '{b.name}' ist kürzer als eine Woche")
        cursor = b.end_date + timedelta(days=1)
    return blocks


def _kept_blocks(s: Session) -> list[Block]:
    """Bestätigte Blöcke vom Anfang des aktuellen Plans: bleiben bei einer Neuplanung erhalten."""
    macro = s.scalars(select(MacroPlan).where(MacroPlan.is_current)).first()
    if not macro:
        return []
    kept = []
    for b in s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all():
        if b.status != "active":
            break
        kept.append(b)
    return kept


def generate_macro(s: Session, today: date, feedback: str | None = None, llm: LLM = call_claude) -> MacroPlan:
    """Neuer Makroplan. Bestätigte Blöcke bleiben erhalten, geplant wird ab dem Ende des letzten."""
    ctx = _context(s, today)
    kept = _kept_blocks(s)
    start = plan_start(today)
    if kept:
        start = max(start, kept[-1].end_date + timedelta(days=1))
    race = date.fromisoformat(ctx["goal"]["race_date"])
    if race < start + timedelta(weeks=2):
        raise PlanningError("Wettkampf liegt zu nah für einen Makroplan")
    out, model = llm(SYSTEM, _macro_prompt(ctx, start, kept, feedback), MacroPlanOut)
    blocks = _normalize_blocks(out.blocks, start, race)

    goal = s.scalars(select(Goal).where(Goal.is_active)).first()
    for old in s.scalars(select(MacroPlan).where(MacroPlan.is_current)).all():
        old.is_current = False
    macro = MacroPlan(goal_id=goal.id, created_at=datetime.now(UTC), model=model, summary=out.summary)
    s.add(macro)
    s.flush()
    for i, b in enumerate(kept):
        b.macro_plan_id = macro.id
        b.idx = i
    for i, b in enumerate(blocks, start=len(kept)):
        s.add(
            Block(
                macro_plan_id=macro.id,
                idx=i,
                name=b.name,
                start_date=b.start_date,
                end_date=b.end_date,
                focus=b.focus,
                objectives=b.objectives,
                weekly_km_start=b.weekly_km_start,
                weekly_km_end=b.weekly_km_end,
            )
        )
    s.commit()
    s.refresh(macro)
    return macro


# --- Blockplan --------------------------------------------------------------


def _pace_s(text: str | None) -> int | None:
    if not text:
        return None
    m = PACE_RE.match(text.strip())
    if not m:
        raise PlanningError(f"Ungültige Pace '{text}'")
    return int(m.group(1)) * 60 + int(m.group(2))


def _validate_sessions(out: BlockPlanOut, block: Block, slugs: set[str]) -> None:
    errors = []
    for x in out.sessions:
        if not block.start_date <= x.date <= block.end_date:
            errors.append(f"{x.title}: Datum {x.date} außerhalb des Blocks")
        if not TIME_RE.match(x.time):
            errors.append(f"{x.title}: Uhrzeit '{x.time}' ungültig")
        if x.solo_athlete is not None and x.solo_athlete not in slugs:
            errors.append(f"{x.title}: unbekannte Person '{x.solo_athlete}'")
        if x.hr_zone is not None and not 1 <= x.hr_zone <= 5:
            errors.append(f"{x.title}: HF-Zone {x.hr_zone} ungültig")
        for t in x.targets:
            if t.athlete not in slugs:
                errors.append(f"{x.title}: Zielwerte für unbekannte Person '{t.athlete}'")
    if not out.sessions:
        errors.append("Block enthält keine Einheiten")
    if errors:
        raise PlanningError("Blockplan ungültig: " + "; ".join(errors[:5]))


def generate_block(s: Session, block_id: int, today: date, feedback: str | None = None, llm: LLM = call_claude) -> Block:
    block = s.get(Block, block_id)
    if not block:
        raise PlanningError("Block nicht gefunden")
    macro = s.get(MacroPlan, block.macro_plan_id)
    if not macro.is_current:
        raise PlanningError("Block gehört zu einem veralteten Makroplan")
    blocks = s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all()
    ctx = _context(s, today)
    slots = _slots_in_range(s, block.start_date, block.end_date)
    out, _ = llm(SYSTEM, _block_prompt(ctx, macro, blocks, block, slots, feedback), BlockPlanOut)

    athletes = {a.slug: a for a in s.scalars(select(Athlete)).all()}
    _validate_sessions(out, block, set(athletes))
    targets = {(i, t.athlete): (_pace_s(t.pace_fast), _pace_s(t.pace_slow), t.note) for i, x in enumerate(out.sessions) for t in x.targets}

    # Bestehende Einheiten des Blocks ersetzen
    old_ids = s.scalars(select(TrainingSession.id).where(TrainingSession.block_id == block.id)).all()
    if old_ids:
        s.execute(delete(SessionTarget).where(SessionTarget.session_id.in_(old_ids)))
        s.execute(delete(TrainingSession).where(TrainingSession.id.in_(old_ids)))

    for orig, x in sorted(enumerate(out.sessions), key=lambda p: (p[1].date, p[1].time)):
        ts = TrainingSession(
            block_id=block.id,
            date=x.date,
            time=x.time,
            kind=x.kind,
            title=x.title,
            description=x.description,
            distance_km=x.distance_km,
            duration_min=x.duration_min,
            hr_zone=x.hr_zone,
            steps=[st.model_dump() for st in x.steps],
            is_test=x.is_test or x.kind == "test",
            athlete_id=athletes[x.solo_athlete].id if x.solo_athlete else None,
        )
        s.add(ts)
        s.flush()
        for slug, a in athletes.items():
            if x.solo_athlete and x.solo_athlete != slug:
                continue
            fast, slow, note = targets.get((orig, slug), (None, None, ""))
            if fast or slow or note:
                s.add(SessionTarget(session_id=ts.id, athlete_id=a.id, pace_min_s_km=fast, pace_max_s_km=slow, note=note))

    block.status = "draft"
    block.plan_notes = out.notes
    block.planned_at = datetime.now(UTC)
    s.commit()
    s.refresh(block)
    return block


# --- Hintergrundjobs --------------------------------------------------------


class JobState:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.label: str | None = None
        self.error: str | None = None
        self.finished_at: datetime | None = None

    def snapshot(self) -> dict:
        return {"running": self.running, "label": self.label, "error": self.error, "finished_at": self.finished_at}


job = JobState()


def _run(label: str, fn: Callable[[], None]) -> None:
    try:
        fn()
        job.error = None
    except PlanningError as e:
        job.error = str(e)
    except Exception as e:  # noqa: BLE001 – Fehler soll in der UI ankommen
        log.exception("Planung fehlgeschlagen")
        job.error = f"Unerwarteter Fehler: {e}"
    finally:
        job.running = False
        job.finished_at = datetime.now(UTC)
        job.lock.release()


def start_job(label: str, fn: Callable[[], None], background: bool = True) -> bool:
    if not job.lock.acquire(blocking=False):
        return False
    job.running, job.label, job.error = True, label, None
    if background:
        threading.Thread(target=_run, args=(label, fn), daemon=True).start()
    else:
        _run(label, fn)
    return True


def macro_job(engine: Engine, feedback: str | None, llm: LLM = call_claude) -> Callable[[], None]:
    def fn():
        today = date.today()
        with Session(engine) as s:
            macro = generate_macro(s, today, feedback, llm)
            blocks = s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all()
            # Läuft noch ein bestätigter Block, plant auto_plan den nächsten rechtzeitig vor dessen Ende
            if not any(b.status == "active" for b in blocks):
                first = blocks[0]
                job.label = f"Plane Block {first.idx + 1}"
                generate_block(s, first.id, today, None, llm)

    return fn


def block_job(engine: Engine, block_id: int, feedback: str | None, llm: LLM = call_claude) -> Callable[[], None]:
    def fn():
        with Session(engine) as s:
            generate_block(s, block_id, date.today(), feedback, llm)

    return fn


def next_block_due(s: Session, today: date) -> Block | None:
    """Nächster ungeplanter Block, wenn der aktive Block in höchstens 3 Tagen endet."""
    macro = s.scalars(select(MacroPlan).where(MacroPlan.is_current)).first()
    if not macro:
        return None
    blocks = s.scalars(select(Block).where(Block.macro_plan_id == macro.id).order_by(Block.idx)).all()
    for cur, nxt in zip(blocks, blocks[1:]):
        if cur.status == "active" and cur.end_date - today <= timedelta(days=3) and nxt.status == "planned":
            return nxt
    return None


def auto_plan(engine: Engine, llm: LLM = call_claude) -> None:
    with Session(engine) as s:
        nxt = next_block_due(s, date.today())
    if nxt:
        start_job(f"Plane Block {nxt.idx + 1}", block_job(engine, nxt.id, None, llm), background=False)
