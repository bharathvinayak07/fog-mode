from __future__ import annotations

from typing import Optional

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.api.dependencies import create_container
from backend.api.errors import register_exception_handlers
from backend.api.routers.crowd import router as crowd_router
from backend.api.routers.journeys import router as journeys_router
from backend.api.routers.stations import router as stations_router
from backend.api.routers.system import router as system_router
from backend.config import Settings, get_settings


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    cfg = settings or get_settings()
    app = FastAPI(
        title="Fog Mode API",
        version=cfg.api_version,
        description=(
            "Station-independent Indian railway connection monitoring and recovery API. "
            "Demo timetables and station layouts are SIMULATED unless marked VERIFIED."
        ),
    )
    app.state.container = create_container(cfg)
    register_exception_handlers(app)

    frontend_dir = cfg.project_root / "frontend"
    if frontend_dir.exists():
        app.mount("/static", StaticFiles(directory=frontend_dir), name="static")

    app.include_router(system_router)
    app.include_router(stations_router)
    app.include_router(crowd_router)
    app.include_router(journeys_router)
    return app


app = create_app()
