"""FastAPI Application factory and entrypoint for PINOCCHIO Full-Stack Platform."""

import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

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

    # CORS configuration for frontend development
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
    app.include_router(portal.page_router)  # /portal - registered before the old UI's catch-all

    # Serve built frontend static assets if dist exists
    frontend_dist = ROOT_DIR.parent / "frontend" / "dist"
    if frontend_dist.exists() and frontend_dist.is_dir():
        app.mount("/assets", StaticFiles(directory=str(frontend_dist / "assets")), name="static_assets")

        @app.get("/{full_path:path}")
        async def serve_spa(request: Request, full_path: str):
            # API requests should not be caught by SPA route
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "API endpoint not found"})
            file_candidate = frontend_dist / full_path
            if file_candidate.is_file():
                return FileResponse(str(file_candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("pinocchio.api.app:app", host="0.0.0.0", port=8000, reload=True)
