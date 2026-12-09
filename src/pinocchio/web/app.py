"""FastAPI Application factory and entrypoint for PINOCCHIO Full-Stack Platform."""

import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure SQLite database and default settings are initialized
    storage = StorageEngine.get_instance()
    storage.initialize()
    yield
    # Shutdown logic if needed
    pass


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="PINOCCHIO AI-Native Patch Correctness Assessment Platform",
        description="Full-stack AI patch assessment engine with budget-aware evidence knapsack optimization, jury consensus, and selective verification.",
        version="1.0.0",
        lifespan=lifespan
    )

    # CORS (the website is served from this same server, so this only matters for API tools)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Allows all origins in development
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register API routers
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
    app.include_router(portal.page_router)  # the website at / (static/site.html)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("pinocchio.web.app:app", host="0.0.0.0", port=8000, reload=True)
