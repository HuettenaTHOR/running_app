from fastapi import APIRouter, BackgroundTasks, Depends
from sqlmodel import Session

from .. import gcal
from ..db import engine, get_session

router = APIRouter(prefix="/api/calendar")


@router.get("/status")
def status(s: Session = Depends(get_session)):
    return gcal.status(s)


@router.post("/sync")
def sync(background: BackgroundTasks):
    if not gcal.is_configured():
        return {"started": False}
    background.add_task(gcal.sync, engine)
    return {"started": True}
