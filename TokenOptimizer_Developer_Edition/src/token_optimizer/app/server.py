"""FastAPI Application Server for Token Optimizer Developer Testing Edition."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from token_optimizer import __version__
from token_optimizer.app.routers import (
    benchmarks,
    custom_cases,
    export,
    history,
    optimizer,
    playground,
    system,
    tests,
)


def create_app() -> FastAPI:
    """Creates and configures the FastAPI application instance."""
    app = FastAPI(
        title="Token Optimizer Developer Testing Edition",
        description="Deterministic 0-1 Knapsack Context Packing & Syntax-Aware Evidence Compressor",
        version=__version__,
    )

    # Enable CORS for local testing and developer tools
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register API routers
    app.include_router(system.router)
    app.include_router(playground.router)
    app.include_router(optimizer.router)
    app.include_router(tests.router)
    app.include_router(benchmarks.router)
    app.include_router(custom_cases.router)
    app.include_router(history.router)
    app.include_router(export.router)

    # Mount static assets if compiled frontend exists
    static_dir = Path(__file__).parent / "static"
    if static_dir.exists() and (static_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app


app = create_app()
