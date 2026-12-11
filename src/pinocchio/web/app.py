"""FastAPI Application factory and entrypoint for PINOCCHIO Full-Stack Platform."""

import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request

from pinocchio.web import access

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
    account,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure SQLite database and default settings are initialized
    storage = StorageEngine.get_instance()
    storage.initialize()
    # v4.1: runs stranded by a crash, restart or closed window would show "Running" forever.
    stranded = storage.fail_orphaned_runs()
    if stranded:
        print(f"PINOCCHIO: marked {stranded} unfinished run(s) from before this start as failed (server restarted).")
    yield
    # Shutdown logic if needed
    pass


LEGACY_API_ENV = "PINOCCHIO_LEGACY_API"
API_DOCS_ENV = "PINOCCHIO_API_DOCS"
"""1 shows the API documentation pages (/docs, /redoc, /openapi.json). Off by default since v4.1
stage D: on a public server they hand anyone a map of every endpoint."""

SAFETY_HEADERS = {
    "X-Content-Type-Options": "nosniff",          # the browser must not guess file types
    "X-Frame-Options": "DENY",                    # no other site may show PINOCCHIO inside a frame
    "Content-Security-Policy": "frame-ancestors 'none'",  # the same, for current browsers
    "Referrer-Policy": "same-origin",             # links to GitHub do not carry PINOCCHIO addresses
}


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
    docs = legacy_api or access.env(API_DOCS_ENV).lower() in {"1", "true", "yes"}
    app = FastAPI(
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        title="PINOCCHIO AI-Native Patch Correctness Assessment Platform",
        description="Full-stack AI patch assessment engine with budget-aware evidence knapsack optimization, jury consensus, and selective verification.",
        version="1.0.0",
        lifespan=lifespan
    )

    @app.middleware("http")
    async def safety_headers(request: Request, call_next):  # noqa: ANN202 - starlette's types
        response = await call_next(request)
        for name, value in SAFETY_HEADERS.items():
            response.headers.setdefault(name, value)
        if access.cookie_secure():  # served over HTTPS: browsers must keep using HTTPS for a year
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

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
    app.include_router(account.router, prefix="/api")
    app.include_router(portal.page_router)  # the website at / (static/site.html)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("pinocchio.web.app:app", host="0.0.0.0", port=8000, reload=True)
