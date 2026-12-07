# Module: Backend API & Persistence

- **API Entrypoint:** `PINOCCHIO/src/pinocchio/api/app.py` (`create_app`, `lifespan`)
- **Routers:** `projects.py`, `repositories.py`, `assessments.py`, `execution.py`, `evaluation.py`, `monitoring.py`
- **Execution Service:** `PINOCCHIO/src/pinocchio/api/services.py` (`AssessmentExecutionService`)
- **Persistence:** `PINOCCHIO/src/pinocchio/storage/database.py` (`StorageEngine`, SQLite WAL mode, 8 tables in `PINOCCHIO/data/pinocchio_app.db`).
- **Website:** Serves `src/pinocchio/api/static/site.html` at `/` (v3; the React `frontend/` was removed). `/api/*` goes to the FastAPI routers.
