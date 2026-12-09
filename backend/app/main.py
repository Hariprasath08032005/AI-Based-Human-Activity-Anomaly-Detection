from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from backend.app.api.v1.auth import ensure_default_roles
from backend.app.api.v1.router import api_router
from backend.app.core.config import get_settings
from backend.app.core.database import Base, SessionLocal, engine
import backend.app.models  # noqa: F401


def _ensure_compatible_columns() -> None:
    insp = inspect(engine)
    if "model_versions" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("model_versions")}
        if "camera_id" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE model_versions ADD COLUMN camera_id INTEGER REFERENCES cameras(id)")
                )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_compatible_columns()
    db = SessionLocal()
    try:
        ensure_default_roles(db)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_app()
