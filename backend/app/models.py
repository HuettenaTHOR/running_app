from datetime import date, datetime

from pydantic import NaiveDatetime
from sqlalchemy import JSON, Column, LargeBinary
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


class StravaToken(SQLModel, table=True):
    athlete_id: int = Field(primary_key=True, foreign_key="athlete.id")
    access_token: str
    refresh_token: str
    expires_at: int  # Unix-Zeit
    scope: str = ""


class StravaSync(SQLModel, table=True):
    athlete_id: int = Field(primary_key=True, foreign_key="athlete.id")
    last_sync_at: datetime | None = None
    last_error: str | None = None


class Activity(SQLModel, table=True):
    id: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": False})  # Strava-ID
    athlete_id: int = Field(foreign_key="athlete.id", index=True)
    name: str
    sport_type: str
    start_date: datetime = Field(index=True)  # UTC
    start_date_local: NaiveDatetime  # Ortszeit ohne Zeitzone
    distance_m: float = 0
    moving_time_s: int = 0
    elapsed_time_s: int = 0
    elevation_gain_m: float = 0
    has_heartrate: bool = False
    average_hr: float | None = None
    max_hr: float | None = None
    best_efforts: list[dict] | None = Field(default=None, sa_column=Column(JSON))
    # zlib-komprimiertes JSON {key: [werte]} mit time, heartrate, velocity_smooth, moving, distance
    streams: bytes | None = Field(default=None, sa_column=Column(LargeBinary))
    # False = Details/Streams müssen noch geladen werden (nur bei Läufen)
    details_fetched: bool = False
