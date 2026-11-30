from datetime import date

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from .models import Athlete, Goal, Preferences


def seed(engine: Engine) -> None:
    with Session(engine) as s:
        if not s.scalars(select(Athlete)).first():
            s.add(Athlete(slug="frederik", name="Frederik"))
            s.add(Athlete(slug="hannah", name="Hannah"))
        if not s.scalars(select(Goal)).first():
            s.add(
                Goal(
                    name="Halbmarathon Köln",
                    race_date=date(2027, 10, 3),
                    distance_m=21097,
                    target_time_s=2 * 3600 + 10 * 60,
                )
            )
        if not s.get(Preferences, 1):
            s.add(Preferences(id=1))
        s.commit()
