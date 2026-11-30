from datetime import date

from fastapi import APIRouter, Depends
from sqlmodel import Session

from .. import progress as progress_mod
from ..db import get_session

router = APIRouter(prefix="/api")


@router.get("/progress")
def get_progress(s: Session = Depends(get_session)):
    return progress_mod.progress(s, date.today())
