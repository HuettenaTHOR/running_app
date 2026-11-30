from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app import chat
from app.api import chat as chat_api
from app.main import app
from app.models import Athlete, Block, ChatMessage, MacroPlan, PlanChange, SessionResult, TrainingSession

TODAY = date.today()


def nulls(**kw):
    base = dict(op=None, session_id=None, date=None, athletes=None, title=None, description=None,
                kind=None, distance_km=None, duration_min=None, hr_zone=None, solo_athlete=None)
    return base | kw


@pytest.fixture
def plan(engine):
    with Session(engine) as s:
        s.add(MacroPlan(id=1, goal_id=1, created_at=datetime.now(UTC), model="t", summary=""))
        s.flush()
        s.add(Block(id=1, macro_plan_id=1, idx=0, name="B1", start_date=TODAY - timedelta(days=3), end_date=TODAY + timedelta(days=10), focus="Grundlage", status="active"))
        s.add(Block(id=2, macro_plan_id=1, idx=1, name="B2", start_date=TODAY + timedelta(days=11), end_date=TODAY + timedelta(days=40), focus="", status="planned"))
        s.flush()
        s.add(TrainingSession(id=1, block_id=1, date=TODAY + timedelta(days=1), kind="long", title="Langer Lauf", distance_km=8.0, hr_zone=2, steps=[], gcal_event_id="ev1"))
        s.add(TrainingSession(id=2, block_id=1, date=TODAY + timedelta(days=3), kind="easy", title="Locker", distance_km=5.0, hr_zone=2, steps=[]))
        s.add(TrainingSession(id=3, block_id=1, date=TODAY + timedelta(days=2), kind="easy", title="Solo", distance_km=4.0, hr_zone=2, steps=[], athlete_id=1))
        s.commit()
    return engine


# --- Vorschläge ---------------------------------------------------------------


def test_proposal_preview_and_apply_in_place(plan):
    with Session(plan) as s:
        pc = chat.create_proposal(
            s,
            "Langer Lauf auf Sonntag, kürzer",
            [
                nulls(op="move", session_id=1, date=(TODAY + timedelta(days=2)).isoformat()),
                nulls(op="update", session_id=1, distance_km=6.0),
                nulls(op="skip", session_id=2, athletes=["hannah"]),
                nulls(op="add", date=(TODAY + timedelta(days=4)).isoformat(), title="Locker 3 km", kind="easy", distance_km=3.0, hr_zone=2, solo_athlete="frederik"),
            ],
            TODAY,
        )
        assert len(pc.preview) == 4
        assert "8 km → 6 km" in pc.preview[1]
        assert "ausgelassen für Hannah" in pc.preview[2]
        assert pc.preview[3].startswith("Neu:") and "Frederik solo" in pc.preview[3]

        chat.apply_change(s, pc.id, TODAY)
        x = s.get(TrainingSession, 1)
        assert x.date == TODAY + timedelta(days=2) and x.distance_km == 6.0
        assert x.gcal_event_id == "ev1"  # gleiche Einheit, gleicher Kalendertermin
        assert s.get(SessionResult, (2, 2)).status == "skipped"
        assert s.get(SessionResult, (2, 1)) is None
        new = s.scalars(select(TrainingSession).where(TrainingSession.title == "Locker 3 km")).one()
        assert new.athlete_id == 1 and new.block_id == 1
        assert s.get(PlanChange, pc.id).status == "applied"
        with pytest.raises(chat.ProposalError):
            chat.apply_change(s, pc.id, TODAY)


@pytest.mark.parametrize(
    "change, msg",
    [
        (nulls(op="move", session_id=99, date=TODAY.isoformat()), "gibt es nicht"),
        (nulls(op="move", session_id=1, date=(TODAY + timedelta(days=20)).isoformat()), "keinem bestätigten Block"),
        (nulls(op="move", session_id=1, date="morgen"), "Ungültiges Datum"),
        (nulls(op="update", session_id=1), "ohne Felder"),
        (nulls(op="update", session_id=1, hr_zone=7), "1-5"),
        (nulls(op="skip", session_id=3, athletes=["hannah"]), "Solo-Einheit"),
        (nulls(op="skip", session_id=2, athletes=["paul"]), "gültige Personen"),
        (nulls(op="add", date=(TODAY - timedelta(days=1)).isoformat(), title="x", kind="easy"), "ab heute"),
    ],
)
def test_invalid_proposals(plan, change, msg):
    with Session(plan) as s, pytest.raises(chat.ProposalError, match=msg):
        chat.create_proposal(s, "x", [change], TODAY)


def test_new_proposal_supersedes_open_one(plan):
    with Session(plan) as s:
        a = chat.create_proposal(s, "a", [nulls(op="update", session_id=2, distance_km=4.0)], TODAY)
        chat.create_proposal(s, "b", [nulls(op="update", session_id=2, distance_km=3.0)], TODAY)
        s.refresh(a)
        assert a.status == "superseded"
        with pytest.raises(chat.ProposalError, match="nicht mehr offen"):
            chat.apply_change(s, a.id, TODAY)


def test_apply_revalidates_against_current_plan(plan):
    with Session(plan) as s:
        pc = chat.create_proposal(s, "a", [nulls(op="update", session_id=2, distance_km=4.0)], TODAY)
        s.get(Block, 1).status = "draft"  # Plan hat sich geändert
        s.commit()
        with pytest.raises(chat.ProposalError):
            chat.apply_change(s, pc.id, TODAY)


def test_context_lists_sessions_with_ids(plan):
    with Session(plan) as s:
        ctx = chat.context(s, TODAY)
    assert "#1 | " in ctx and "Langer Lauf" in ctx and "solo frederik" in ctx
    assert "B2" not in ctx  # nur bestätigte Blöcke


# --- Gesprächsablauf ------------------------------------------------------------


class FakeLLM:
    """Ruft beim ersten Schritt das Tool auf, beim zweiten antwortet es mit Text."""

    def __init__(self, tool_input=None, bad_first=False):
        self.calls = []
        self.tool_input = tool_input
        self.bad_first = bad_first

    def __call__(self, system, messages, tools):
        self.calls.append([dict(m) for m in messages])
        step = len(self.calls)
        last = messages[-1]["content"]
        if self.tool_input and step == 1:
            inp = self.tool_input
            if self.bad_first:
                inp = {"summary": "x", "changes": [nulls(op="move", session_id=99, date=TODAY.isoformat())]}
            return [{"type": "text", "text": "Ich schlage vor:"}, {"type": "tool_use", "id": "t1", "name": "propose_changes", "input": inp}], "tool_use"
        if self.bad_first and step == 2:
            assert last[0]["is_error"]
            return [{"type": "tool_use", "id": "t2", "name": "propose_changes", "input": self.tool_input}], "tool_use"
        return [{"type": "text", "text": "Bitte in der App bestätigen."}], "end_turn"


def test_send_question_without_change(plan):
    llm = FakeLLM()
    with Session(plan) as s:
        user, reply = chat.send(s, 1, "Wie viel laufen wir morgen?", llm, TODAY)
    assert user.content == "Wie viel laufen wir morgen?" and user.athlete_id == 1
    assert reply.content == "Bitte in der App bestätigen." and reply.change_id is None
    prompt = llm.calls[0][-1]["content"]
    assert "Aktueller Stand" in prompt and "Frederik: Wie viel laufen wir morgen?" in prompt


def test_send_creates_proposal_and_history_is_text_only(plan):
    inp = {"summary": "Sonntag statt Samstag", "changes": [nulls(op="move", session_id=1, date=(TODAY + timedelta(days=2)).isoformat())]}
    llm = FakeLLM(tool_input=inp)
    with Session(plan) as s:
        _, reply = chat.send(s, 2, "Langer Lauf geht Samstag nicht", llm, TODAY)
        assert reply.change_id is not None
        assert reply.content == "Ich schlage vor:\n\nBitte in der App bestätigen."
        # Zweite Runde des Tool-Loops bekommt den Assistenten-Inhalt unverändert zurück
        assert llm.calls[1][-2]["content"][1]["type"] == "tool_use"
        assert llm.calls[1][-1]["content"][0]["tool_use_id"] == "t1"

        llm2 = FakeLLM()
        chat.send(s, 1, "Danke", llm2, TODAY)
    msgs = llm2.calls[0]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[0]["content"].startswith("Hannah: Langer Lauf")
    assert isinstance(msgs[1]["content"], str)  # keine Denk- oder Tool-Blöcke aus früheren Runden


def test_tool_errors_are_returned_to_model(plan):
    inp = {"summary": "ok", "changes": [nulls(op="update", session_id=2, distance_km=4.0)]}
    llm = FakeLLM(tool_input=inp, bad_first=True)
    with Session(plan) as s:
        _, reply = chat.send(s, 1, "Mach Freitag kürzer", llm, TODAY)
    assert reply.change_id is not None and len(llm.calls) == 3


# --- API -----------------------------------------------------------------------


def test_chat_api_flow(client, plan):
    inp = {"summary": "kürzer", "changes": [nulls(op="update", session_id=2, distance_km=4.0)]}
    app.dependency_overrides[chat_api.get_llm] = lambda: FakeLLM(tool_input=inp)
    try:
        r = client.post("/api/chat", json={"athlete_id": 1, "text": "Freitag kürzer bitte"})
        assert r.status_code == 200
        reply = r.json()[1]
        assert reply["change"]["status"] == "proposed" and reply["change"]["preview"]
        cid = reply["change"]["id"]
        assert client.post(f"/api/chat/changes/{cid}/apply").json()["status"] == "applied"
        assert client.post(f"/api/chat/changes/{cid}/reject").status_code == 409
        hist = client.get("/api/chat").json()
        assert [m["role"] for m in hist] == ["user", "assistant"] and hist[1]["change"]["status"] == "applied"
        assert client.post("/api/chat", json={"athlete_id": 1, "text": "  "}).status_code == 400
    finally:
        app.dependency_overrides.pop(chat_api.get_llm, None)
    with Session(plan) as s:
        assert s.get(TrainingSession, 2).distance_km == 4.0
