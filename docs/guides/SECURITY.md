# Security Policy & Release Audit

## Secrets & Credentials Policy
- **Zero packaged secrets:** No `.env` files, API keys, Bearer tokens, private keys, cloud credentials, or user databases are included in `PINOCCHIO_v2_4_FINAL_RELEASE.zip`.
- **Placeholder template only:** `config/.env.example` contains commented placeholders only.
- **SQLite isolation:** No development or test `pinocchio_app.db` files are packaged; `PINOCCHIO/data/` starts clean with `.gitkeep`.

## Path Traversal & Repository Isolation
- `PINOCCHIO/src/pinocchio/api/routes/repositories.py` validates uploaded ZIP paths and file-read paths against the repository storage root to prevent directory traversal (`../`) outside the extracted repo directory.
- `tests/unit/test_t8_security_isolation.py` verifies sealed-oracle isolation.

## Verification Checklist
Before creating `PINOCCHIO_v2_4_FINAL_RELEASE.zip`, the release directory is scanned for:
1. `.env` files, `.venv`, `node_modules`, `__pycache__`, `.db` files
2. Hardcoded local machine paths (``, `C:\Users\...`)
3. Secret token prefixes (`sk-`, `ghp_`, `gsk_`, `nvapi-`, `AIza`)
4. Integrity verification via `RELEASE_MANIFEST.json` and `SHA256SUMS.txt`.
