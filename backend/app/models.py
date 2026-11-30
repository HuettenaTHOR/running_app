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


class MacroPlan(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id")
    created_at: datetime
    model: str
    summary: str
    is_current: bool = True


class Block(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    macro_plan_id: int = Field(foreign_key="macroplan.id", index=True)
    idx: int  # 0-basiert
    name: str
    start_date: date
    end_date: date
    focus: str
    objectives: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    weekly_km_start: float | None = None
    weekly_km_end: float | None = None
    # planned = nur Rahmen aus dem Makroplan, draft = Einheiten geplant, wartet auf Bestätigung,
    # active = bestätigt
    status: str = "planned"
    plan_notes: str | None = None  # Begründung des Blockplaners
    planned_at: datetime | None = None


class TrainingSession(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    block_id: int = Field(foreign_key="block.id", index=True)
    date: date
    kind: str  # easy | long | intervals | tempo | recovery | test | race | strides
    title: str
    description: str = ""
    distance_km: float | None = None
    duration_min: int | None = None
    hr_zone: int | None = None  # Zielzone (1-5) für den Hauptteil
    steps: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    is_test: bool = False
    # None = gemeinsame Einheit, sonst Solo-Extra dieser Person
    athlete_id: int | None = Field(default=None, foreign_key="athlete.id")
    # Google-Kalender
    gcal_event_id: str | None = None
    gcal_hash: str | None = None  # Hash des zuletzt geschriebenen Termins
    gcal_date: date | None = None  # zuletzt in den Termin geschriebenes Datum (Echo-Erkennung)
    gcal_removed: bool = False  # Termin im Kalender gelöscht -> nicht neu anlegen


class SessionTarget(SQLModel, table=True):
    session_id: int = Field(foreign_key="trainingsession.id", primary_key=True)
    athlete_id: int = Field(foreign_key="athlete.id", primary_key=True)
    pace_min_s_km: int | None = None  # schnellste Pace
    pace_max_s_km: int | None = None  # langsamste Pace
    note: str = ""


class SessionResult(SQLModel, table=True):
    """Soll/Ist einer Einheit pro Person. manual = vom Nutzer gesetzt, bleibt bei Neuberechnung."""

    session_id: int = Field(foreign_key="trainingsession.id", primary_key=True)
    athlete_id: int = Field(foreign_key="athlete.id", primary_key=True)
    activity_id: int | None = Field(default=None, foreign_key="activity.id")
    status: str  # done | partial | skipped
    manual: bool = False
    volume_pct: int | None = None  # Ist-Distanz bzw. -Dauer im Verhältnis zum Soll
    quality_pct: int | None = None  # Zeit im Zielbereich bzw. Belastungsanteil
    quality_label: str | None = None


class KeyValue(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str | None = None


class PlanChange(SQLModel, table=True):
    """Vom Chat vorgeschlagene Planänderung; wird erst nach Bestätigung angewendet."""

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime
    summary: str
    ops: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    preview: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    status: str = "proposed"  # proposed | applied | rejected | superseded


class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime
    athlete_id: int | None = Field(default=None, foreign_key="athlete.id")  # Absender bei Nutzer-Nachrichten
    role: str  # user | assistant
    content: str
    change_id: int | None = Field(default=None, foreign_key="planchange.id")
