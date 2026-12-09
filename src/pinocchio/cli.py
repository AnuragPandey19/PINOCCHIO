"""The `pinocchio` command: verify a pull request from a terminal, check the setup, sign in to GitHub.

    pinocchio verify apache/commons-lang/pull/1919            # verdict in about 1-2 minutes
    pinocchio verify <link> --budget 1000 --json              # machine-readable answer
    pinocchio verify <link> --user anurag                     # also show it in that user's History
    pinocchio check                                           # is this machine ready?
    pinocchio login / pinocchio logout                        # save or remove a GitHub token

A run from here goes through exactly the same steps as one from the website, and uses the same
data folder. It takes its turn with the model like any other run (core/model_gate.py), so the
website and this command never call the model at the same time.

Exit codes, for scripts and CI: 0 ACCEPT, 1 REJECT, 2 no verdict, 3 the run failed or could not start.
Verdicts are advisory: a person should still review the change.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from typing import Any, Sequence

EXIT = {"ACCEPT": 0, "REJECT": 1, "ABSTAIN": 2}
EXIT_FAILED = 3


def _print(text: str = "") -> None:
    print(text, flush=True)


def _progress(text: str) -> None:
    """Progress goes to stderr, so `--json` output on stdout stays clean for scripts."""
    print(text, file=sys.stderr, flush=True)


# ------------------------------------------------------------------ verify
def run_verify(link: str, budget: int, user: str | None) -> dict[str, Any]:
    """Fetch the PR, run the pipeline in this process, return a summary. Raises SystemExit on errors."""
    from fastapi import BackgroundTasks, HTTPException

    from pinocchio.core.pipeline import AssessmentExecutionService, _load_env_file
    from pinocchio.core.storage import StorageEngine
    from pinocchio.web.routes import gateway, portal

    _load_env_file()
    storage = StorageEngine.get_instance()
    storage.initialize()
    if user:
        portal._ensure_tables(storage)
        with storage.connection() as conn:
            if not conn.execute("SELECT 1 FROM portal_users WHERE username = ?", (user,)).fetchone():
                raise SystemExit(f"No website account called {user!r} on this machine. Leave out --user, "
                                 "or create the account on the website first.")
    _progress(f"Fetching {link} from GitHub ...")
    try:
        fetched = gateway.fetch_from_github(
            gateway.GatewayFetchRequest(url=link.strip(), token_budget=budget, execute=False),
            BackgroundTasks(), storage)
    except HTTPException as exc:
        raise SystemExit(f"Could not start: {exc.detail}") from exc
    run_id = fetched["assessment"]["id"]
    if user:
        context = {k: fetched.get(k) for k in ("context_files", "context_source", "context_truncated", "ci_status",
                                                 "ci_checks", "warnings", "github_api_calls", "base_commit")}
        with storage.connection() as conn:
            conn.execute("INSERT INTO portal_runs VALUES (?,?,?,?,?)",
                         (run_id, user, link.strip(), json.dumps(context), portal._now().isoformat()))
    _progress(f"Running {run_id} (about 1-2 minutes; waits if the model is busy) ...")
    AssessmentExecutionService(storage)._execute_pipeline_sync(run_id)
    return summarise(storage, run_id, link)


def summarise(storage: Any, run_id: str, link: str) -> dict[str, Any]:
    with storage.connection() as conn:
        a = dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (run_id,)).fetchone())
        jury = [dict(r) for r in conn.execute(
            "SELECT role, verdict_signal, confidence, reasoning_summary, is_fallback, fallback_reason "
            "FROM jury_opinions WHERE assessment_id = ? ORDER BY id", (run_id,))]
    return {
        "id": run_id, "link": link, "title": a.get("title"), "status": a.get("status"),
        "verdict": a.get("verdict"), "decision_rule": a.get("decision_rule"), "score": a.get("rule_score"),
        "explanation": a.get("explanation"), "error": a.get("error_message"),
        "seconds": round((a.get("duration_ms") or 0) / 1000, 1),
        "jury": [{"role": j["role"], "vote": j["verdict_signal"], "confidence": j["confidence"],
                  "reason": j["reasoning_summary"], "model_used": not j["is_fallback"]} for j in jury],
        "advisory": "Verdicts are advisory; the score is not a calibrated probability. A person should review the change.",
    }


def print_summary(s: dict[str, Any], user: str | None) -> None:
    word = {"ACCEPT": "ACCEPT - looks like a real fix", "REJECT": "REJECT - likely not a real fix",
            "ABSTAIN": "NO VERDICT - needs a human reviewer"}.get(s["verdict"] or "", s["status"])
    _print()
    _print(f"  {s['title'] or s['link']}")
    if s["status"] != "COMPLETED":
        _print(f"  The run failed: {s['error'] or 'unknown error'}")
        return
    score = f"  (score {s['score']:+.3f})" if isinstance(s["score"], (int, float)) else ""
    _print(f"  Verdict: {word}{score}")
    _print(f"  {s['explanation']}")
    _print()
    for j in s["jury"]:
        if j["role"] == "EVIDENCE_GROUNDING":
            continue  # rule-based; see the website's patch check
        source = "" if j["model_used"] else "  [model not used]"
        _print(f"  {j['role'].replace('_', ' ').title():<14} {j['vote']:<10} {round(j['confidence'] * 100):>3}%  {j['reason']}{source}")
    _print()
    _print(f"  Took {s['seconds']} s. {s['advisory']}")
    if user:
        _print(f"  On the website: http://127.0.0.1:8000/#/run/{s['id']}")


# ------------------------------------------------------------------ check, login, logout
def run_check() -> int:
    from pinocchio.core.setup_check import run_checks

    result = run_checks()
    mark = {"ok": "ok  ", "warn": "warn", "fail": "FAIL"}
    for c in result["checks"]:
        _print(f"  [{mark[c['status']]}] {c['title']}: {c['message']}")
        if c["fix"] and c["status"] != "ok":
            _print(f"         Fix: {c['fix']}")
    _print()
    _print("  Ready to verify." if result["ready"] else "  Not ready to verify: fix the FAIL lines above.")
    return 0 if result["ready"] else 1


def run_login(token: str | None) -> int:
    from pinocchio.core.errors import GatewayError
    from pinocchio.ingest.github.client import GitHubClient
    from pinocchio.web import auth

    raw = token or getpass.getpass("GitHub token (read-only is enough; input is hidden): ")
    try:
        cleaned = auth.clean_token(raw)
        with GitHubClient(cleaned) as client:
            who = auth.verify_token(client)
    except GatewayError as exc:
        _print(f"  GitHub did not accept that token: {exc}")
        return 1
    path = auth.save_token(cleaned, who.login)
    _print(f"  Signed in to GitHub as {who.login}. Token saved to {path} ({auth.mask(cleaned)}).")
    return 0


def run_logout() -> int:
    from pinocchio.web import auth

    _print("  Saved GitHub token removed." if auth.delete_token() else "  No saved GitHub token to remove.")
    return 0


# ------------------------------------------------------------------ entry point
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pinocchio", description="Advisory verification of GitHub pull requests.")
    sub = p.add_subparsers(dest="command", required=True)
    v = sub.add_parser("verify", help="verify one pull request or commit")
    v.add_argument("link", help="for example apache/commons-lang/pull/1919")
    v.add_argument("--budget", type=int, default=1500, choices=[500, 1000, 1500, 2000],
                   help="tokens of related code gathered for the reader (default 1500)")
    v.add_argument("--json", action="store_true", help="print the result as JSON")
    v.add_argument("--user", help="also show the run in this website account's History")
    sub.add_parser("check", help="check that this machine is ready")
    lg = sub.add_parser("login", help="save a GitHub token (asked for, hidden)")
    lg.add_argument("--token", help=argparse.SUPPRESS)  # for scripts; typing it here leaves it in shell history
    sub.add_parser("logout", help="remove the saved GitHub token")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return run_check()
    if args.command == "login":
        return run_login(args.token)
    if args.command == "logout":
        return run_logout()
    try:
        summary = run_verify(args.link, args.budget, args.user)
    except SystemExit as exc:
        _progress(f"  {exc}")
        return EXIT_FAILED
    if args.json:
        _print(json.dumps(summary, indent=2))
    else:
        print_summary(summary, args.user)
    return EXIT_FAILED if summary["status"] != "COMPLETED" else EXIT.get(summary["verdict"], 2)


if __name__ == "__main__":
    sys.exit(main())
