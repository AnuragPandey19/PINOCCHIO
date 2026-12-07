# Website (v3)

- **Location:** `PINOCCHIO/src/pinocchio/api/static/site.html` - one file with its own CSS and JavaScript, no build step.
- **Served at:** `/` by the FastAPI app (`api/routes/portal.py`, `page_router`). The old `/portal` link redirects to `/#/dashboard`.
- **Routing:** hash routes. Public: `#/`, `#/how`, `#/about`, `#/contact`, `#/signin`, `#/signup`. Signed in: `#/dashboard`, `#/verify`, `#/repos`, `#/repo/<id>/<open|closed|all>`, `#/history`, `#/run/<id>`, `#/messages`, `#/settings`.
- **API:** everything goes through `/api/portal/*` (see the docstring at the top of `routes/portal.py`).
- **Browser storage:** only the theme and the default token budget (`localStorage`); accounts, runs, repositories and messages live in the server's SQLite database.
- **History:** the React + Vite dashboard that lived in `frontend/` up to v2.4 was removed in v3.
