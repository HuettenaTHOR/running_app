from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from .. import chat, gcal
from ..db import engine, get_session
from ..models import ChatMessage, PlanChange

router = APIRouter(prefix="/api/chat")
SessionDep = Depends(get_session)


def get_llm():
    return chat.call_claude


class ChangeView(BaseModel):
    id: int
    summary: str
    preview: list[str]
    status: str


class MessageView(BaseModel):
    id: int
    created_at: datetime
    athlete_id: int | None
    role: str
    content: str
    change: ChangeView | None


def _views(s: Session, msgs: list[ChatMessage]) -> list[MessageView]:
    out = []
    for m in msgs:
        pc = s.get(PlanChange, m.change_id) if m.change_id else None
        out.append(
            MessageView(
                **m.model_dump(exclude={"change_id"}),
                change=ChangeView(id=pc.id, summary=pc.summary, preview=pc.preview, status=pc.status) if pc else None,
            )
        )
    return out


@router.get("", response_model=list[MessageView])
def history(limit: int = 100, s: Session = SessionDep):
    msgs = s.scalars(select(ChatMessage).order_by(ChatMessage.id.desc()).limit(limit)).all()[::-1]
    return _views(s, msgs)


class SendIn(BaseModel):
    athlete_id: int
    text: str


@router.post("", response_model=list[MessageView])
def send(body: SendIn, s: Session = SessionDep, llm=Depends(get_llm)):
    try:
        msgs = chat.send(s, body.athlete_id, body.text, llm)
    except chat.ChatError as e:
        raise HTTPException(400, str(e)) from e
    return _views(s, msgs)


@router.post("/changes/{change_id}/apply", response_model=ChangeView)
def apply(change_id: int, s: Session = SessionDep):
    try:
        pc = chat.apply_change(s, change_id)
    except chat.ProposalError as e:
        raise HTTPException(409, str(e)) from e
    gcal.sync_in_background(engine)
    return ChangeView(id=pc.id, summary=pc.summary, preview=pc.preview, status=pc.status)


@router.post("/changes/{change_id}/reject", response_model=ChangeView)
def reject(change_id: int, s: Session = SessionDep):
    try:
        pc = chat.reject_change(s, change_id)
    except chat.ProposalError as e:
        raise HTTPException(409, str(e)) from e
    return ChangeView(id=pc.id, summary=pc.summary, preview=pc.preview, status=pc.status)
