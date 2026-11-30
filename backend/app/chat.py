"""Chat für kleine Planänderungen: Claude schlägt vor, die Läufer bestätigen."""

import json
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import anthropic
from sqlmodel import Session, select

from . import results
from .config import settings
from .models import (
    Athlete,
    AvailabilitySlot,
    Block,
    ChatMessage,
    Goal,
    MacroPlan,
    PlanChange,
    SessionResult,
    TrainingSession,
)

log = logging.getLogger(__name__)

MODEL = "claude-sonnet-5-5"
HISTORY = 20  # frühere Nachrichten als Kontext
MAX_STEPS = 4  # Tool-Runden pro Nachricht
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
KINDS = ["easy", "long", "intervals", "tempo", "recovery", "strides", "test", "race"]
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


class ChatError(Exception):
    pass


class ProposalError(Exception):
    pass


SYSTEM = """Du bist der Trainingsassistent von zwei Läufern, die nach einem gemeinsamen Plan trainieren. Du beantwortest Fragen zum Plan und zu ihren Läufen und passt den Plan bei Bedarf an.

Anpassungen:
- Änderungen machst du ausschließlich mit dem Tool propose_changes. Sie werden den Läufern als Vorschlag angezeigt und erst nach ihrer Bestätigung übernommen. Schreibe also nie, dass etwas bereits geändert ist.
- Ändern kannst du nur Einheiten aus der Liste im Kontext, über ihre ID. Möglich sind: verschieben (move), anpassen (update), für Personen auslassen (skip) und eine Einheit hinzufügen (add). Das Datum muss im Zeitraum des jeweiligen Blocks liegen.
- Halte Änderungen klein und auf die nächsten Tage bis zwei Wochen beschränkt. Für grundlegende Umplanungen empfiehl, den Makroplan in der App neu zu erstellen.
- Trainingsgrundsätze: Gemeinsames Laufen hat Vorrang. Verpasste Einheiten nicht nachholen oder zusammenschieben; nach Krankheit locker und kürzer wieder einsteigen; keine zwei harten Einheiten an aufeinanderfolgenden Tagen; der Wochenumfang steigt höchstens um etwa 10 %.
- Wenn eine Bitte unklar ist (z. B. wer krank ist oder wie lange), frag kurz nach, statt zu raten.

Stil: Deutsch, sachlich, knapp, höchstens 4 Sätze oder eine kurze Liste. Keine Floskeln, keine Emojis. Sprich die Person mit Namen an, wenn es hilft.
Nenne Einheiten in Antworten über Wochentag, Datum und Titel, nie über ihre ID.
Format: Die App zeigt reinen Text. Kein Markdown (keine Sternchen, Rauten oder Tabellen); Aufzählungen mit "- " am Zeilenanfang."""

TOOL = {
    "name": "propose_changes",
    "description": (
        "Schlägt Änderungen an geplanten Einheiten vor. Die Läufer sehen eine Vorschau und bestätigen selbst. "
        "Nur verwenden, wenn die Läufer eine Änderung wünschen oder einer vorgeschlagenen Änderung zustimmen. "
        "Felder, die für eine Operation nicht gebraucht werden, auf null setzen."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "Ein Satz, was sich ändert und warum."},
            "changes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "op": {"type": "string", "enum": ["move", "update", "skip", "add"]},
                        "session_id": {"type": ["integer", "null"], "description": "ID der Einheit (nicht bei add)"},
                        "date": {"type": ["string", "null"], "description": "YYYY-MM-DD, für move und add"},
                        "athletes": {
                            "type": ["array", "null"],
                            "items": {"type": "string"},
                            "description": "Slugs der Personen, für skip",
                        },
                        "title": {"type": ["string", "null"]},
                        "description": {"type": ["string", "null"]},
                        "kind": {"anyOf": [{"type": "string", "enum": KINDS}, {"type": "null"}]},
                        "distance_km": {"type": ["number", "null"]},
                        "duration_min": {"type": ["integer", "null"]},
                        "hr_zone": {"type": ["integer", "null"]},
                        "solo_athlete": {"type": ["string", "null"], "description": "Slug bei Solo-Einheit (add)"},
                    },
                    "required": [
                        "op", "session_id", "date", "athletes", "title", "description",
                        "kind", "distance_km", "duration_min", "hr_zone", "solo_athlete",
                    ],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["summary", "changes"],
        "additionalProperties": False,
    },
}


# --- Kontext ----------------------------------------------------------------


def _active_blocks(s: Session) -> list[Block]:
    macro = s.scalars(select(MacroPlan).where(MacroPlan.is_current)).first()
    if not macro:
        return []
    return s.scalars(
        select(Block).where(Block.macro_plan_id == macro.id, Block.status == "active").order_by(Block.idx)
    ).all()


def _fmt_day(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d:%d.%m.}"


def _session_line(x: TrainingSession, athletes: list[Athlete], rows: dict, today: date) -> str:
    vol = " ".join(v for v in [f"{x.distance_km:g} km" if x.distance_km else "", f"{x.duration_min} min" if x.duration_min else ""] if v)
    who = "gemeinsam" if x.athlete_id is None else f"solo {next(a.slug for a in athletes if a.id == x.athlete_id)}"
    status = []
    for a in athletes:
        if x.athlete_id is not None and x.athlete_id != a.id:
            continue
        st = results.status_for(x, rows.get((x.id, a.id)), today)
        if st != "planned":
            status.append(f"{a.slug}: {st}")
    parts = [
        f"#{x.id}",
        f"{x.date.isoformat()} ({_fmt_day(x.date)})",
        x.kind,
        x.title,
        vol,
        f"Z{x.hr_zone}" if x.hr_zone else "",
        who,
        f"[{', '.join(status)}]" if status else "",
    ]
    return " | ".join(p for p in parts if p)


def context(s: Session, today: date) -> str:
    athletes = s.scalars(select(Athlete).order_by(Athlete.id)).all()
    goal = s.scalars(select(Goal).where(Goal.is_active)).first()
    slots = s.scalars(select(AvailabilitySlot).order_by(AvailabilitySlot.weekday)).all()
    blocks = _active_blocks(s)
    lines = [f"Heute: {today.isoformat()} ({_fmt_day(today)})"]
    if goal:
        lines.append(f"Ziel: {goal.name}, {goal.race_date.isoformat()}, {goal.distance_m / 1000:g} km")
    for a in athletes:
        extra = f", Hinweise: {a.constraints_text}" if a.constraints_text else ""
        lines.append(f"Person {a.slug} ({a.name}): HF-Zonen-Obergrenzen Z1-Z4 {a.hr_zone_bounds}{extra}")
    days = [
        WEEKDAYS[x.weekday] + (" (lang)" if x.is_long_run else "") + ("" if x.athlete_id is None else f" solo {next(a.slug for a in athletes if a.id == x.athlete_id)}")
        for x in slots
    ]
    lines.append("Trainingstage: " + ", ".join(days))
    if not blocks:
        lines.append("Es gibt noch keinen bestätigten Block, also nichts zu ändern.")
        return "\n".join(lines)

    ids = [b.id for b in blocks]
    sessions = s.scalars(
        select(TrainingSession)
        .where(TrainingSession.block_id.in_(ids), TrainingSession.date >= today - timedelta(days=14))
        .order_by(TrainingSession.date, TrainingSession.id)
    ).all()
    rows = {
        (r.session_id, r.athlete_id): r
        for r in s.scalars(select(SessionResult).where(SessionResult.session_id.in_([x.id for x in sessions]))).all()
    }
    for b in blocks:
        lines += ["", f"Block {b.idx + 1} '{b.name}' {b.start_date.isoformat()} bis {b.end_date.isoformat()}: {b.focus}"]
        lines += [f"  Ziele: {'; '.join(b.objectives)}"] if b.objectives else []
        lines += ["  Einheiten (ID | Datum | Typ | Titel | Umfang | Zone | wer | Status):"]
        lines += ["  " + _session_line(x, athletes, rows, today) for x in sessions if x.block_id == b.id]
    return "\n".join(lines)


# --- Vorschläge -------------------------------------------------------------


def _vol(x) -> str:
    return " / ".join(v for v in [f"{x.distance_km:g} km" if x.distance_km else "", f"{x.duration_min} min" if x.duration_min else ""] if v)


def build_proposal(s: Session, summary: str, changes: list[dict], today: date) -> tuple[list[dict], list[str]]:
    """Prüft die Änderungen gegen den aktuellen Plan und erzeugt eine lesbare Vorschau."""
    blocks = _active_blocks(s)
    if not blocks:
        raise ProposalError("Es gibt keinen bestätigten Block.")
    block_ids = {b.id for b in blocks}
    athletes = {a.slug: a for a in s.scalars(select(Athlete)).all()}
    names = {a.id: a.name for a in athletes.values()}
    if not changes:
        raise ProposalError("Keine Änderungen angegeben.")

    def parse_date(v) -> date:
        try:
            return date.fromisoformat(v)
        except (TypeError, ValueError):
            raise ProposalError(f"Ungültiges Datum: {v!r}") from None

    def block_for(d: date) -> Block:
        b = next((b for b in blocks if b.start_date <= d <= b.end_date), None)
        if not b:
            raise ProposalError(f"{d.isoformat()} liegt in keinem bestätigten Block.")
        return b

    ops, preview = [], []
    for c in changes:
        op = c.get("op")
        if op == "add":
            d = parse_date(c.get("date"))
            b = block_for(d)
            if d < today:
                raise ProposalError("Neue Einheiten nur ab heute.")
            if not c.get("title") or c.get("kind") not in KINDS:
                raise ProposalError("add braucht title und kind.")
            solo = c.get("solo_athlete")
            if solo is not None and solo not in athletes:
                raise ProposalError(f"Unbekannte Person: {solo}")
            if c.get("hr_zone") is not None and not 1 <= c["hr_zone"] <= 5:
                raise ProposalError("hr_zone muss 1-5 sein.")
            ops.append({**c, "block_id": b.id})
            who = f" ({athletes[solo].name} solo)" if solo else ""
            preview.append(f"Neu: {_fmt_day(d)} {c['title']}{who}")
            continue

        x = s.get(TrainingSession, c.get("session_id") or 0)
        if not x or x.block_id not in block_ids:
            raise ProposalError(f"Einheit #{c.get('session_id')} gibt es nicht im bestätigten Plan.")
        if op == "move":
            d = parse_date(c.get("date"))
            if block_for(d).id != x.block_id:
                raise ProposalError(f"#{x.id} kann nur innerhalb ihres Blocks verschoben werden.")
            ops.append({"op": "move", "session_id": x.id, "date": d.isoformat()})
            preview.append(f"{x.title}: {_fmt_day(x.date)} → {_fmt_day(d)}")
        elif op == "update":
            fields = {k: c.get(k) for k in ("title", "description", "kind", "distance_km", "duration_min", "hr_zone")}
            fields = {k: v for k, v in fields.items() if v is not None}
            if not fields:
                raise ProposalError(f"update für #{x.id} ohne Felder.")
            if "kind" in fields and fields["kind"] not in KINDS:
                raise ProposalError(f"Unbekannter Typ {fields['kind']}")
            if "hr_zone" in fields and not 1 <= fields["hr_zone"] <= 5:
                raise ProposalError("hr_zone muss 1-5 sein.")
            ops.append({"op": "update", "session_id": x.id, "fields": fields})
            after = TrainingSession(**{**x.model_dump(), **fields})
            desc = []
            if _vol(after) != _vol(x):
                desc.append(f"{_vol(x) or '–'} → {_vol(after)}")
            if after.title != x.title:
                desc.append(f"„{after.title}“")
            if after.hr_zone != x.hr_zone:
                desc.append(f"Z{x.hr_zone} → Z{after.hr_zone}")
            if after.kind != x.kind:
                desc.append(f"{KIND_LABELS.get(x.kind, x.kind)} → {KIND_LABELS.get(after.kind, after.kind)}")
            if "description" in fields and not desc:
                desc.append("Beschreibung angepasst")
            preview.append(f"{_fmt_day(x.date)} {x.title}: {', '.join(desc)}")
        elif op == "skip":
            slugs = c.get("athletes") or []
            if not slugs or any(sl not in athletes for sl in slugs):
                raise ProposalError(f"skip für #{x.id} braucht gültige Personen.")
            if x.athlete_id is not None and any(athletes[sl].id != x.athlete_id for sl in slugs):
                raise ProposalError(f"#{x.id} ist eine Solo-Einheit von {names[x.athlete_id]}.")
            ops.append({"op": "skip", "session_id": x.id, "athletes": slugs})
            preview.append(f"{_fmt_day(x.date)} {x.title}: ausgelassen für {', '.join(athletes[sl].name for sl in slugs)}")
        else:
            raise ProposalError(f"Unbekannte Operation {op!r}")
    return ops, preview


def create_proposal(s: Session, summary: str, changes: list[dict], today: date) -> PlanChange:
    ops, preview = build_proposal(s, summary, changes, today)
    for old in s.scalars(select(PlanChange).where(PlanChange.status == "proposed")).all():
        old.status = "superseded"
    pc = PlanChange(created_at=datetime.now(UTC), summary=summary, ops=ops, preview=preview)
    s.add(pc)
    s.commit()
    s.refresh(pc)
    return pc


def apply_change(s: Session, change_id: int, today: date | None = None) -> PlanChange:
    """Wendet einen Vorschlag an. Einheiten werden in-place geändert (Kalendertermine bleiben dieselben)."""
    today = today or date.today()
    pc = s.get(PlanChange, change_id)
    if not pc or pc.status != "proposed":
        raise ProposalError("Vorschlag ist nicht mehr offen.")
    # Erneut prüfen: der Plan kann sich seit dem Vorschlag geändert haben
    reconstructed = []
    for op in pc.ops:
        if op["op"] == "update":
            reconstructed.append({"op": "update", "session_id": op["session_id"], **op["fields"]})
        else:
            reconstructed.append(op)
    build_proposal(s, pc.summary, reconstructed, today)

    athletes = {a.slug: a for a in s.scalars(select(Athlete)).all()}
    skips = []
    for op in pc.ops:
        if op["op"] == "add":
            s.add(
                TrainingSession(
                    block_id=op["block_id"],
                    date=date.fromisoformat(op["date"]),
                    kind=op["kind"],
                    title=op["title"],
                    description=op.get("description") or "",
                    distance_km=op.get("distance_km"),
                    duration_min=op.get("duration_min"),
                    hr_zone=op.get("hr_zone"),
                    steps=[],
                    athlete_id=athletes[op["solo_athlete"]].id if op.get("solo_athlete") else None,
                )
            )
            continue
        x = s.get(TrainingSession, op["session_id"])
        if op["op"] == "move":
            x.date = date.fromisoformat(op["date"])
        elif op["op"] == "update":
            for k, v in op["fields"].items():
                setattr(x, k, v)
        elif op["op"] == "skip":
            skips += [(x.id, athletes[sl].id) for sl in op["athletes"]]
    pc.status = "applied"
    s.commit()
    for sid, aid in skips:
        results.set_manual(s, sid, aid, None, skipped=True)
    results.recompute(s)
    return pc


def reject_change(s: Session, change_id: int) -> PlanChange:
    pc = s.get(PlanChange, change_id)
    if not pc or pc.status != "proposed":
        raise ProposalError("Vorschlag ist nicht mehr offen.")
    pc.status = "rejected"
    s.commit()
    return pc


# --- Gespräch ---------------------------------------------------------------

LLM = Callable[[str, list[dict], list[dict]], tuple[list[Any], str]]


def call_claude(system: str, messages: list[dict], tools: list[dict]) -> tuple[list[Any], str]:
    if not settings.anthropic_api_key:
        raise ChatError("ANTHROPIC_API_KEY fehlt in der .env")
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=3, timeout=120)
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},
            system=system,
            messages=messages,
            tools=tools,
        )
    except anthropic.RateLimitError as e:
        raise ChatError("Claude ist gerade ausgelastet, bitte gleich nochmal versuchen.") from e
    except anthropic.APIStatusError as e:
        raise ChatError(f"Claude-API-Fehler {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise ChatError("Claude-API nicht erreichbar") from e
    log.info("Chat %s: in=%s out=%s stop=%s", resp.model, resp.usage.input_tokens, resp.usage.output_tokens, resp.stop_reason)
    return resp.content, resp.stop_reason


def _get(block, key):
    return block.get(key) if isinstance(block, dict) else getattr(block, key, None)


def send(s: Session, athlete_id: int, text: str, llm: LLM = call_claude, today: date | None = None) -> list[ChatMessage]:
    """Nachricht verarbeiten. Gibt die neue Nutzer- und Antwortnachricht zurück."""
    today = today or date.today()
    athlete = s.get(Athlete, athlete_id)
    if not athlete:
        raise ChatError("Unbekanntes Profil")
    text = text.strip()
    if not text:
        raise ChatError("Leere Nachricht")

    # Verlauf als reiner Text: keine Denkblöcke früherer Runden, damit keine Historie verändert wird
    past = s.scalars(select(ChatMessage).order_by(ChatMessage.id.desc()).limit(HISTORY)).all()[::-1]
    names = {a.id: a.name for a in s.scalars(select(Athlete)).all()}
    messages: list[dict] = []
    for m in past:
        content = f"{names.get(m.athlete_id, '')}: {m.content}" if m.role == "user" else m.content
        if messages and messages[-1]["role"] == m.role:
            messages[-1]["content"] += "\n\n" + content
        else:
            messages.append({"role": m.role, "content": content})
    if messages and messages[0]["role"] == "assistant":
        messages.pop(0)
    turn = f"Aktueller Stand:\n{context(s, today)}\n\n{athlete.name}: {text}"
    if messages and messages[-1]["role"] == "user":
        messages[-1]["content"] += "\n\n" + turn
    else:
        messages.append({"role": "user", "content": turn})

    user_msg = ChatMessage(created_at=datetime.now(UTC), athlete_id=athlete_id, role="user", content=text)
    s.add(user_msg)
    s.commit()

    reply_parts: list[str] = []
    change: PlanChange | None = None
    for _ in range(MAX_STEPS):
        content, stop = llm(SYSTEM, messages, [TOOL])
        messages.append({"role": "assistant", "content": content})  # unverändert zurückgeben
        reply_parts += [_get(b, "text") for b in content if _get(b, "type") == "text" and _get(b, "text")]
        if stop == "refusal":
            reply_parts.append("Darauf kann ich nicht eingehen.")
            break
        tool_uses = [b for b in content if _get(b, "type") == "tool_use"]
        if not tool_uses:
            break
        tool_results = []
        for tu in tool_uses:
            inp = _get(tu, "input") or {}
            if _get(tu, "name") != "propose_changes" or stop == "max_tokens":
                tool_results.append({"type": "tool_result", "tool_use_id": _get(tu, "id"), "is_error": True, "content": "Unbekanntes oder unvollständiges Tool"})
                continue
            try:
                change = create_proposal(s, inp.get("summary", ""), inp.get("changes") or [], today)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": _get(tu, "id"),
                        "content": "Vorschlag gespeichert, die Läufer sehen eine Vorschau:\n"
                        + "\n".join(change.preview)
                        + "\nFasse in einem Satz zusammen und bitte um Bestätigung in der App.",
                    }
                )
            except ProposalError as e:
                tool_results.append({"type": "tool_result", "tool_use_id": _get(tu, "id"), "is_error": True, "content": str(e)})
        messages.append({"role": "user", "content": tool_results})

    reply = ChatMessage(
        created_at=datetime.now(UTC),
        role="assistant",
        content="\n\n".join(reply_parts) or ("Vorschlag erstellt." if change else "Keine Antwort erhalten."),
        change_id=change.id if change else None,
    )
    s.add(reply)
    s.commit()
    s.refresh(user_msg)
    s.refresh(reply)
    return [user_msg, reply]
