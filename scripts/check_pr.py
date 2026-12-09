r"""Run one GitHub PR through PINOCCHIO v4 with the model switched off and print what happened.

Usage (from PINOCCHIO_v4):  .venv\Scripts\python.exe scripts\check_pr.py [PR-URL] [BUDGET]
Data goes to a temporary folder, never to PINOCCHIO_v4\data. No model is called.
"""
import json, os, shutil, sqlite3, sys, tempfile, warnings

warnings.filterwarnings("ignore")
url = sys.argv[1] if len(sys.argv) > 1 else "https://github.com/apache/commons-lang/pull/1919"
budget = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
TMP = tempfile.mkdtemp(prefix="pinocchio-check-")
os.environ.update(PINOCCHIO_NO_DOTENV="1", PINOCCHIO_LLM_PROVIDER="off", PINOCCHIO_DATA_DIR=TMP, PINOCCHIO_LEGACY_API="1")

from fastapi.testclient import TestClient
from pinocchio.web.app import app
from pinocchio.core.storage import StorageEngine
from pinocchio.budget.tokenizer import tokenizer_status

r = TestClient(app).post("/api/gateway/fetch", json={"url": url, "token_budget": budget})
assert r.status_code == 201, r.text[:500]
aid = r.json()["assessment"]["id"]
db = sqlite3.connect(StorageEngine.get_instance().db_path)
a = db.execute("select status, verdict, explanation, error_message from assessments where id=?", (aid,)).fetchone()
tm = db.execute("select raw_tokens, retained_tokens, budget, protected_chunks from token_metrics where assessment_id=?", (aid,)).fetchone()
ev = db.execute("select category, is_protected, tokens, score, file_path, symbol_name, start_line, end_line from evidence_items where assessment_id=? order by is_protected desc, score desc", (aid,)).fetchall()
tr = db.execute("select stages_json from execution_traces where assessment_id=?", (aid,)).fetchone()
stages = json.loads(tr[0]) if tr else []
retrieval = next((s.get("metrics", {}).get("retrieval") for s in stages if s.get("name") == "Semantic Dependency Retrieval"), None)
jury = next((s.get("metrics", {}) for s in stages if s.get("name") == "Evidence Jury Deliberation"), {})
print(json.dumps({
    "tokenizer": tokenizer_status()["mode"],
    "status": a[0], "verdict": a[1], "explanation": a[2], "error": a[3],
    "candidate_tokens": tm[0] if tm else None, "kept_tokens": tm[1] if tm else None,
    "budget": tm[2] if tm else None, "protected_chunks": tm[3] if tm else None,
    "evidence_kept": len(ev),
    "jury_context": jury.get("jury_context"), "evidence_sent_to_jury": jury.get("evidence_sent_to_jury"),
    "retrieval": retrieval,
    "stage_seconds": {s.get("name"): round((s.get("duration_ms") or 0) / 1000, 2) for s in stages},
    "evidence": [{"category": c, "protected": bool(p), "tokens": t, "score": s, "file": f, "symbol": sym, "lines": f"{a}-{b}"}
                 for c, p, t, s, f, sym, a, b in ev][:25],
}, indent=1))
db.close()
shutil.rmtree(TMP, ignore_errors=True)  # the temporary data folder (database, downloaded project)
