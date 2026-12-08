r"""Step 6, part 2: run every frozen patch twice and save each result. Calls the model.

    $env:PYTHONPATH = ''
    .venv\Scripts\python.exe research\scripts\step6_run.py

Arms (the ONLY difference is the code evidence):
* patch_only  the jury sees the patch alone (the v3 study's setting)
* full_v4     the v4 pipeline: protected change and tests, retrieved and budgeted code
Both use the same jury, built exactly as the product pipeline builds it, no issue text, the
same rebuilt diff, and Rule A for the verdict (Rule B and the v3 thresholds are recorded too).
One model call at a time. Results are appended to runs.jsonl; run it again to resume.
A run where the model did not answer is retried once, then recorded as "model_failed".
Data (database, downloaded projects) goes to research/experiments/v4_step6/work/, not data/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments" / "v4_step6"
os.environ.setdefault("PINOCCHIO_DATA_DIR", str(EXP / "work"))
os.environ.setdefault("PINOCCHIO_LLM_BASE_URL", "http://127.0.0.1:1234/v1")  # as start_pinocchio.bat
os.environ.setdefault("PINOCCHIO_LLM_MAX_TOKENS", "1024")
sys.path.insert(0, str(ROOT.parent / "src"))
sys.path.insert(0, str(ROOT))

from pinocchio.core import pipeline as services  # noqa: E402
from pinocchio.core.decision.rules import decide, jury_score  # noqa: E402
from pinocchio.core.paths import data_dir  # noqa: E402
from pinocchio.core.storage import StorageEngine  # noqa: E402
from pinocchio.ingest.github.client import GitHubClient  # noqa: E402
from pinocchio.ingest.github.diffparse import parse_unified_diff  # noqa: E402
from pinocchio.ingest.github.links import parse_repo_link  # noqa: E402
from pinocchio.ingest.github.selection import is_test_path  # noqa: E402
from pinocchio.ingest.github.snapshot import download_snapshot, list_files  # noqa: E402
from pinocchio.jury.engine import EvidenceJuryEngine  # noqa: E402
from pinocchio.web import auth  # noqa: E402

ARMS = ("patch_only", "full_v4")
MAX_FILES = 40  # as the web app


def context_files(diff: str, available: list[str]) -> list[str]:
    """Same rules as the web app: changed files, their tests, other source in the same folders."""
    have, chosen = set(available), []
    changed = [fp.base_path for fp in parse_unified_diff(diff)]
    stems = {PurePosixPath(p).stem for p in changed}
    tests = sorted(p for p in available if is_test_path(p) and any(s in PurePosixPath(p).stem for s in stems))
    folders = {str(PurePosixPath(p).parent) for p in changed}
    siblings = sorted(p for p in available if str(PurePosixPath(p).parent) in folders and p.endswith(".java")
                      and not is_test_path(p))
    for p in changed + tests + siblings:
        if p in have and p not in chosen and len(chosen) < MAX_FILES:
            chosen.append(p)
    return chosen


def opinions_record(opinions) -> list[dict]:
    return [{"role": o.role.value, "signal": o.verdict_signal.value, "confidence": o.confidence,
             "fallback": bool(o.is_fallback), "reason": getattr(o, "fallback_reason", "")} for o in opinions]


def verdicts(opinions) -> dict:
    return {"rule_a": decide(opinions, "rule_a").verdict, "rule_b": decide(opinions, "rule_b").verdict,
            "support_share": decide(opinions, "support_share").verdict, "jury_score": jury_score(opinions)}


def model_failed(opinions) -> bool:
    return any(o["fallback"] for o in opinions if o["role"] != "EVIDENCE_GROUNDING")


def run_patch_only(diff: str) -> dict:
    llm, status = services.build_jury_llm()
    if llm is None:
        raise SystemExit(f"No model: {status}. Start LM Studio and load the model first.")
    engine = EvidenceJuryEngine(llm_callable=llm, provider=str(status["provider"]),
                                requested_model=llm.name, actual_model=llm.name)
    report = engine.evaluate_patch(patch_diff=diff, evidence_pool={}, ci_status="UNKNOWN", issue_text="")
    return {"opinions": opinions_record(report.opinions), **verdicts(report.opinions), "model": llm.name}


class _Op:  # rebuild just what the rules read, from stored opinions
    def __init__(self, d: dict) -> None:
        from pinocchio.jury.models import VerdictSignal
        self.verdict_signal, self.confidence = VerdictSignal(d["verdict_signal"]), d["confidence"]
        self.is_fallback, self.role = bool(d["is_fallback"]), d["role"]


def run_full(patch: dict, snapshot_path: Path, budget: int) -> dict:
    storage = StorageEngine.get_instance()
    manifest = context_files(patch["diff"], list_files(snapshot_path))
    repo_id = "repo_" + hashlib.sha256(str(snapshot_path).encode()).hexdigest()[:12]
    if storage.get_repository(repo_id) is None:
        storage.create_repository(repo_id=repo_id, name=patch["repo"], source_type="git", storage_path=str(snapshot_path),
                                  file_count=len(manifest), total_bytes=0, languages={"java": len(manifest)},
                                  files_manifest=manifest)
    aid = "asm_" + hashlib.sha256(f"{patch['patch_id']}{time.time()}".encode()).hexdigest()[:12]
    storage.create_assessment(assessment_id=aid, title=patch["patch_id"], patch_diff=patch["diff"],
                              patch_hash=patch["diff_sha256"], repository_id=repo_id, token_budget=budget)
    services.AssessmentExecutionService(storage)._execute_pipeline_sync(aid)
    a = storage.get_assessment(aid)
    ops = storage.get_jury_opinions(aid)
    with storage.connection() as conn:
        tm = conn.execute("SELECT raw_tokens, retained_tokens FROM token_metrics WHERE assessment_id=?", (aid,)).fetchone()
        stages = json.loads(conn.execute("SELECT stages_json FROM execution_traces WHERE assessment_id=?", (aid,)).fetchone()[0])
    retrieval = next((s["metrics"].get("retrieval") for s in stages if s.get("name") == "Semantic Dependency Retrieval"), None)
    if a["status"] != "COMPLETED":
        return {"error": a.get("error_message"), "opinions": []}
    rule_ops = [_Op(o) for o in ops]
    return {
        "assessment_id": aid, "pipeline_verdict": a["verdict"], **verdicts(rule_ops),
        "opinions": [{"role": o["role"], "signal": o["verdict_signal"], "confidence": o["confidence"],
                      "fallback": bool(o["is_fallback"]), "reason": o.get("fallback_reason") or ""} for o in ops],
        "candidate_tokens": tm[0] if tm else None, "kept_tokens": tm[1] if tm else None,
        "context_files": len(manifest), "retrieval": retrieval,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(EXP / "manifest.json"))
    ap.add_argument("--out", default=str(EXP / "runs.jsonl"))
    ap.add_argument("--budget", type=int, default=1500)
    args = ap.parse_args()
    if os.environ.get("PINOCCHIO_DECISION_RULE", "rule_a") != "rule_a":
        raise SystemExit("Unset PINOCCHIO_DECISION_RULE: the measurement uses Rule A.")
    m = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    out = Path(args.out)
    done = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["status"] in ("ok", "model_failed"):
                done.add((r["patch_id"], r["arm"]))
    storage = StorageEngine(db_path=data_dir() / "step6.db")
    StorageEngine._instance = storage
    source = auth.resolve_token()
    client = GitHubClient(source.token if source else None)
    total = len(m["patches"]) * len(ARMS)
    for i, patch in enumerate(m["patches"]):
        snapshot = None
        for arm in ARMS:
            if (patch["patch_id"], arm) in done:
                continue
            if arm == "full_v4" and snapshot is None:
                snapshot = download_snapshot(client, parse_repo_link(patch["repo"]), patch["base_commit"], data_dir() / "repos")
            result, status = {}, "model_failed"
            for attempt in (1, 2):
                started = time.perf_counter()
                result = run_patch_only(patch["diff"]) if arm == "patch_only" else run_full(patch, snapshot.path, args.budget)
                result["seconds"] = round(time.perf_counter() - started, 1)
                if result.get("error"):
                    status = "error"
                    break
                if not model_failed(result["opinions"]):
                    status = "ok"
                    break
            record = {"patch_id": patch["patch_id"], "label": patch["label"], "arm": arm, "status": status,
                      "attempts": attempt, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **result}
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            n_done = sum(1 for _ in out.open(encoding="utf-8"))
            print(f"[{n_done}/{total}] {patch['patch_id']} {arm}: {status} rule_a={result.get('rule_a')} "
                  f"score={result.get('jury_score')} ({result.get('seconds')} s)", flush=True)


if __name__ == "__main__":
    main()
