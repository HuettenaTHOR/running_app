from datetime import date, timedelta

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from .models import Athlete, Goal, Preferences


def seed(engine: Engine) -> None:
    with Session(engine) as s:
        if not s.scalars(select(Athlete)).first():
            s.add(Athlete(slug="frederik", name="Frederik"))
            s.add(Athlete(slug="hannah", name="Hannah"))
        if not s.scalars(select(Goal)).first():
            # Platzhalter, das echte Ziel wird in den Einstellungen gesetzt
            in_16_weeks = date.today() + timedelta(weeks=16)
            s.add(
                Goal(
                    name="Mein Laufziel",
                    race_date=in_16_weeks + timedelta(days=6 - in_16_weeks.weekday()),
                    distance_m=10000,
                    target_time_s=3600,
                )
            )
        if not s.get(Preferences, 1):
            s.add(Preferences(id=1))
        s.commit()
