"""FastAPI Application factory and entrypoint for PINOCCHIO Full-Stack Platform."""

import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Ensure package roots are in sys.path
SRC_DIR = Path(__file__).resolve().parent.parent.parent
ROOT_DIR = SRC_DIR.parent
DEV_OPT_SRC = ROOT_DIR.parent / "TokenOptimizer_Developer_Edition" / "src"
OPT_DIR = ROOT_DIR / "token_optimizer"

for p in [str(SRC_DIR), str(ROOT_DIR), str(DEV_OPT_SRC), str(OPT_DIR)]:
    if Path(p).is_dir() and p not in sys.path:
        sys.path.insert(0, p)

from pinocchio.storage.database import StorageEngine
from pinocchio.api.routes import projects, repositories, assessments, execution, evaluation, monitoring, gateway, portal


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
    app.include_router(evaluation.router, prefix="/api")
    app.include_router(monitoring.router, prefix="/api")
    app.include_router(gateway.router, prefix="/api")
    app.include_router(portal.router, prefix="/api")
    app.include_router(portal.page_router)  # the website at / (static/site.html)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("pinocchio.api.app:app", host="0.0.0.0", port=8000, reload=True)
