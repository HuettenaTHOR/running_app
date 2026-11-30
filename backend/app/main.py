from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .api import settings as settings_api
from .config import settings
from .db import engine, init_db
from .seed import seed


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(engine)
    seed(engine)
    yield


app = FastAPI(title="Laufplaner", lifespan=lifespan)
app.include_router(settings_api.router)

static = Path(settings.static_dir)
if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True), name="static")
