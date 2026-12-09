"""FastAPI Application factory and entrypoint for PINOCCHIO Full-Stack Platform."""

import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI

from pinocchio.core.storage import StorageEngine
from pinocchio.web.routes import (
    projects,
    repositories,
    assessments,
    execution,
    monitoring,
    gateway,
    portal,
    setup,
    feedback,
    queue,
    team,
    github_login,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure SQLite database and default settings are initialized
    storage = StorageEngine.get_instance()
    storage.initialize()
    yield
    # Shutdown logic if needed
    pass


LEGACY_API_ENV = "PINOCCHIO_LEGACY_API"


def legacy_api_enabled() -> bool:
    return os.environ.get(LEGACY_API_ENV, "").strip().lower() in {"1", "true", "yes"}


def create_app(legacy_api: bool | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    v4.1 security fix (10 Dec 2026): the v3 API (/api/projects, /api/repositories, /api/assessments,
    /api/execution, /api/monitoring, /api/gateway) checks no sign-in, so anyone who could reach the
    server could read every user's runs and the code downloaded with the owner's GitHub token, and
    start runs. The website never uses it (everything goes through the signed-in /api/portal), so it
    is now OFF unless PINOCCHIO_LEGACY_API=1 (tests and research scripts on this machine only).
    CORS is gone too: the site is served by this same server, and allow_origins=["*"] let any web
    page open in the browser call this server and read the answers.
    """
    if legacy_api is None:
        legacy_api = legacy_api_enabled()
    app = FastAPI(
        title="PINOCCHIO AI-Native Patch Correctness Assessment Platform",
        description="Full-stack AI patch assessment engine with budget-aware evidence knapsack optimization, jury consensus, and selective verification.",
        version="1.0.0",
        lifespan=lifespan
    )

    if legacy_api:  # v3 API without sign-in: local tests and research scripts only
        app.include_router(projects.router, prefix="/api")
        app.include_router(repositories.router, prefix="/api")
        app.include_router(assessments.router, prefix="/api")
        app.include_router(execution.router, prefix="/api")
        app.include_router(execution.execution_router, prefix="/api")
        app.include_router(monitoring.router, prefix="/api")
        app.include_router(gateway.router, prefix="/api")
    app.include_router(portal.router, prefix="/api")
    app.include_router(setup.router, prefix="/api")
    app.include_router(feedback.router, prefix="/api")
    app.include_router(queue.router, prefix="/api")
    app.include_router(team.router, prefix="/api")
    app.include_router(github_login.router, prefix="/api")
    app.include_router(portal.page_router)  # the website at / (static/site.html)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("pinocchio.web.app:app", host="0.0.0.0", port=8000, reload=True)
