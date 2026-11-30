import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import gcal, planner, strava
from .api import calendar as calendar_api
from .api import chat as chat_api
from .api import plan as plan_api
from .api import progress as progress_api
from .api import settings as settings_api
from .api import strava as strava_api
from .config import settings
from .db import engine, init_db
from .seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(engine)
    seed(engine)
    scheduler = BackgroundScheduler(timezone="UTC")
    if settings.enable_scheduler:
        scheduler.add_job(
            strava.sync_all,
            "interval",
            minutes=15,
            args=[engine],
            next_run_time=datetime.now(UTC) + timedelta(seconds=30),
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            gcal.sync,
            "interval",
            minutes=15,
            args=[engine],
            next_run_time=datetime.now(UTC) + timedelta(seconds=60),
            max_instances=1,
            coalesce=True,
        )
        # Nächsten Block 3 Tage vor Ende des aktiven Blocks planen
        scheduler.add_job(planner.auto_plan, "cron", hour=5, args=[engine], max_instances=1, coalesce=True)
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Laufplaner", lifespan=lifespan)
app.include_router(settings_api.router)
app.include_router(strava_api.router)
app.include_router(plan_api.router)
app.include_router(calendar_api.router)
app.include_router(chat_api.router)
app.include_router(progress_api.router)

static = Path(settings.static_dir)
if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True), name="static")
