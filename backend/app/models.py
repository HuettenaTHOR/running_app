from datetime import date

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


class Athlete(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(unique=True, index=True)
    name: str
    # Freitext: Einschränkungen und feste Termine außerhalb von Strava
    constraints_text: str = ""
    # Obergrenzen Zone 1..4 in bpm (Zone 5 = darüber); None = noch nicht gesetzt
    hr_zone_bounds: list[int] | None = Field(default=None, sa_column=Column(JSON))
    strava_athlete_id: int | None = None


class Goal(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    race_date: date
    distance_m: int
    target_time_s: int
    is_active: bool = True


class AvailabilitySlot(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    weekday: int  # 0 = Montag
    time: str  # "HH:MM"
    is_long_run: bool = False
    # None = gemeinsamer Termin, sonst Solo-Tag dieser Person
    athlete_id: int | None = Field(default=None, foreign_key="athlete.id")


class Preferences(SQLModel, table=True):
    id: int | None = Field(default=1, primary_key=True)
    runs_per_week: int = 3
    zone_time_threshold_pct: int = 80
    distance_threshold_pct: int = 90
