from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from jobhunt.config import Config, DEFAULT_DATA_DIR
from jobhunt.db.engine import Database

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup
    from jobhunt.core.scheduler import SchedulerService
    scheduler = SchedulerService(app.state.config, app.state.db)
    app.state.scheduler = scheduler
    scheduler.start()
    yield
    # shutdown
    scheduler.stop()
    app.state.db.close()


def create_app(data_dir: Path = DEFAULT_DATA_DIR) -> FastAPI:
    config = Config(data_dir=data_dir)
    db = Database(config.db_path)
    db.init_schema()

    app = FastAPI(title="JobHunt", docs_url="/api/docs", lifespan=lifespan)
    app.state.db = db
    app.state.config = config

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    from jobhunt.api.settings import router as settings_router
    app.include_router(settings_router, prefix="/api/settings")

    from jobhunt.api.profile import router as profile_router
    app.include_router(profile_router, prefix="/api/profile")

    from jobhunt.api.scanner import router as scanner_router
    app.include_router(scanner_router, prefix="/api")

    from jobhunt.api.apply import router as apply_router
    app.include_router(apply_router, prefix="/api")

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

    return app
