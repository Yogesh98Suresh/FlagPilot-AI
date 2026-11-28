"""FastAPI application entrypoint for FlagPilot AI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.api.auth_routes import public_router, router as auth_router
from app.core.config import get_settings


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Schema creation/upgrades are explicit Alembic operations. Never perform
    # DDL or stamp/migrate an existing database as a side effect of app startup.
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="FlagPilot AI API",
        description="AI-powered Flagsmith experiment trustworthiness investigation backend.",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(public_router)
    app.include_router(auth_router)
    app.include_router(api_router)
    return app


app = create_app()
