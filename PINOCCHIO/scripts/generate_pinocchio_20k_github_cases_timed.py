#!/usr/bin/env python3
"""Continuously collect verified, public, merged GitHub PRs for PINOCCHIO.

The manifest is an evaluation-input list only. Merge status is never interpreted
as a correctness or overfitting label. All accepted fields come from GitHub's API.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import random
import re
import signal
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

API = "https://api.github.com"
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"
CSV_PATH = OUTPUT / "pinocchio_20k_github_cases.csv"
JSON_PATH = OUTPUT / "pinocchio_20k_github_cases.json"
MD_PATH = OUTPUT / "pinocchio_20k_github_cases.md"
STATE_PATH = OUTPUT / ".pinocchio_20k_github_cases_state.json"

LANGUAGES = [
    "Python", "Java", "JavaScript", "TypeScript", "C", "C++", "Go", "Rust",
    "Ruby", "PHP", "Kotlin", "Swift", "C#", "Scala", "Dart", "R",
    "Objective-C", "Perl", "Lua", "Haskell", "Elixir", "Clojure", "Erlang",
    "Julia", "Fortran", "Zig", "Nim", "Groovy", "Shell",
]
CHANGE_TERMS = [
    "bug", "regression", "crash", "exception", "edge case", "boundary",
    "null", "error handling", "security", "vulnerability", "CVE",
    "performance", "optimization", "concurrency", "race condition",
    "deadlock", "memory leak", "resource leak", "API", "compatibility",
    "breaking change", "dependency", "database", "SQL", "schema", "parser",
    "serialization", "validation", "configuration", "network", "protocol",
    "CLI", "test fix", "refactor", "cleanup", "build", "compiler", "CI",
    "GitHub Actions", "feature", "enhancement", "migration", "documentation",
]
FIELDS = [
    "id", "github_url", "repository", "owner", "repo", "pr_number",
    "commit_sha", "base_sha", "language", "project", "change_type", "title",
    "description", "files_changed", "additions", "deletions", "source",
    "source_url", "verification_status",
]
CODE_DOC_EXTENSIONS = {
    ".py", ".pyi", ".java", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
    ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".go", ".rs", ".rb",
    ".php", ".kt", ".kts", ".swift", ".cs", ".scala", ".sc", ".dart",
    ".r", ".m", ".mm", ".pl", ".lua", ".hs", ".ex", ".exs", ".clj",
    ".cljs", ".erl", ".hrl", ".jl", ".f", ".f90", ".f95", ".zig", ".nim",
    ".groovy", ".sh", ".bash", ".zsh", ".sql", ".html", ".css", ".scss",
    ".json", ".yaml", ".yml", ".toml", ".xml", ".md", ".rst", ".txt",
    ".adoc", ".tex",
}
STOP = False
LOG = logging.getLogger("pinocchio_manifest")


def stop_handler(_signum: int, _frame: Any) -> None:
    global STOP
    STOP = True
    LOG.info("Stop requested; current cycle will finish and save before exit.")


def load_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        LOG.warning("Could not read %s (%s); starting from fallback.", path, exc)
        return fallback


class GitHub:
    def __init__(self, min_pause: float, max_retries: int) -> None:
        self.headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "PINOCCHIO-GitHub-Evaluation-Manifest/2.0",
        }
        token = os.getenv("GITHUB_TOKEN")
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.min_pause = min_pause
        self.max_retries = max_retries
        self.rate_limit_events = 0
        self.last_request = 0.0

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = path if path.startswith("https://") else API + path
        if params:
            url = f"{url}?{urlencode(params)}"
        for attempt in range(self.max_retries + 1):
            elapsed = time.monotonic() - self.last_request
            if elapsed < self.min_pause:
                time.sleep(self.min_pause - elapsed)
            try:
                request = Request(url, headers=self.headers)
                with urlopen(request, timeout=30) as response:
                    body = response.read()
                    status = response.status
                    response_headers = response.headers
                self.last_request = time.monotonic()
            except HTTPError as exc:
                self.last_request = time.monotonic()
                body = exc.read()
                status = exc.code
                response_headers = exc.headers
            except (URLError, TimeoutError, OSError) as exc:
                if attempt == self.max_retries:
                    raise RuntimeError(f"GitHub request failed: {exc}") from exc
                wait = min(300, 2**attempt + random.random())
                LOG.warning("Network error; retrying in %.1fs: %s", wait, exc)
                time.sleep(wait)
                continue

            if status == 200:
                return json.loads(body)
            if status == 404:
                return None
            if status in (403, 429) or status >= 500:
                self.rate_limit_events += int(status in (403, 429))
                retry_after = response_headers.get("Retry-After")
                remaining = response_headers.get("X-RateLimit-Remaining")
                reset = response_headers.get("X-RateLimit-Reset")
                if status == 403 and remaining == "0" and reset:
                    wait = max(1, int(reset) - int(time.time()) + 2)
                elif retry_after:
                    wait = max(1, int(float(retry_after)))
                elif status in (403, 429):
                    wait = min(900, 60 * (2**attempt) + random.randint(0, 30))
                else:
                    wait = min(300, 2**attempt + random.random())
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"GitHub HTTP {status} after retries: {body[:300].decode(errors='replace')}"
                    )
                LOG.warning("GitHub HTTP %s; waiting %.1fs before retry.", status, wait)
                time.sleep(wait)
                continue
            raise RuntimeError(f"GitHub HTTP {status}: {body[:300].decode(errors='replace')}")
        raise RuntimeError("GitHub request exhausted retries")


def make_query_specs() -> list[tuple[str, str, str]]:
    """Build finite, varied language/category/year queries to get beyond 1k caps."""
    specs: list[tuple[str, str, str]] = []
    current_year = datetime.now(UTC).year
    years = list(range(2008, current_year + 1))
    for language in LANGUAGES:
        for term in CHANGE_TERMS:
            for year in years:
                specs.append((language, term, f"{year}-01-01..{year}-12-31"))
    random.Random(20_000).shuffle(specs)
    return specs


def query_candidates(api: GitHub, spec: tuple[str, str, str], count: int) -> list[dict[str, Any]]:
    language, term, date_range = spec
    query = f'is:pr is:merged language:"{language}" "{term}" in:title,body created:{date_range}'
    found: list[dict[str, Any]] = []
    for page in range(1, 11):
        data = api.get("/search/issues", {"q": query, "per_page": 100, "page": page, "sort": "created"})
        if not data:
            break
        items = data.get("items", [])
        found.extend(items)
        if len(items) < 100 or len(found) >= count:
            break
    random.shuffle(found)
    return found[:count]


def classify_change(title: str, body: str) -> str:
    text = f"{title} {body}".lower()
    groups = {
        "security": ("security", "vulnerability", "cve"),
        "bug_fix": ("bug", "fix", "crash", "regression", "exception"),
        "performance": ("performance", "optimization", "faster", "slow"),
        "concurrency": ("concurrency", "race condition", "deadlock", "thread"),
        "tests": ("test", "tests", "testing", "coverage"),
        "dependency": ("dependency", "dependencies", "upgrade", "bump"),
        "documentation": ("documentation", "docs", "readme", "typo"),
        "build_ci": ("build", "compiler", "compile", "ci", "workflow"),
        "refactor": ("refactor", "cleanup", "simplify"),
        "feature": ("feature", "implement", "enhancement", "support"),
    }
    for name, terms in groups.items():
        if any(term in text for term in terms):
            return name
    return "other"


def public_github_pr_url(url: str, owner: str, repo: str, number: int) -> bool:
    parsed = urlparse(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc.lower() == "github.com"
        and parsed.path.rstrip("/") == f"/{owner}/{repo}/pull/{number}"
    )


def verify_candidate(api: GitHub, item: dict[str, Any]) -> dict[str, Any] | None:
    match = re.fullmatch(r"https://api\.github\.com/repos/([^/]+)/([^/]+)/issues/(\d+)", item.get("url", ""))
    if not match or "pull_request" not in item:
        return None
    owner, repo, number = match.group(1), match.group(2), int(match.group(3))
    pr = api.get(f"/repos/{owner}/{repo}/pulls/{number}")
    if not pr or pr.get("state") != "closed" or not pr.get("merged_at"):
        return None
    repo_data = api.get(f"/repos/{owner}/{repo}")
    if not repo_data or repo_data.get("private") is not False or repo_data.get("archived"):
        return None
    head = (pr.get("head") or {}).get("sha")
    base = (pr.get("base") or {}).get("sha")
    merge_sha = pr.get("merge_commit_sha")
    commit = head or merge_sha
    if not commit or not re.fullmatch(r"[0-9a-fA-F]{40,64}", commit):
        return None
    if not base or not re.fullmatch(r"[0-9a-fA-F]{40,64}", base):
        return None
    html_url = pr.get("html_url", "")
    if not public_github_pr_url(html_url, owner, repo, number):
        return None

    files: list[dict[str, Any]] = []
    for page in range(1, 31):
        page_data = api.get(f"/repos/{owner}/{repo}/pulls/{number}/files", {"per_page": 100, "page": page})
        if not isinstance(page_data, list):
            return None
        files.extend(page_data)
        if len(page_data) < 100:
            break
    if not files or not any(Path(f.get("filename", "")).suffix.lower() in CODE_DOC_EXTENSIONS for f in files):
        return None
    title = pr.get("title") or ""
    body = pr.get("body") or ""
    if not title.strip():
        return None
    return {
        "github_url": html_url,
        "repository": f"{owner}/{repo}",
        "owner": owner,
        "repo": repo,
        "pr_number": number,
        "commit_sha": commit.lower(),
        "base_sha": base.lower(),
        "language": repo_data.get("language") or "",
        "project": f"{owner}/{repo}",
        "change_type": classify_change(title, body),
        "title": title,
        "description": body,
        "files_changed": pr.get("changed_files", len(files)),
        "additions": pr.get("additions", ""),
        "deletions": pr.get("deletions", ""),
        "source": "GitHub REST API",
        "source_url": f"https://api.github.com/repos/{owner}/{repo}/pulls/{number}",
        "verification_status": "verified_public_merged_code_or_docs_change",
    }


def identities(records: list[dict[str, Any]]) -> tuple[set[str], set[tuple[str, int]], set[str], set[tuple[str, str]]]:
    urls, repo_prs, shas, repo_shas = set(), set(), set(), set()
    for row in records:
        url = (row.get("github_url") or "").rstrip("/").lower()
        repo = (row.get("repository") or "").lower()
        sha = (row.get("commit_sha") or "").lower()
        try:
            number = int(row.get("pr_number"))
        except (TypeError, ValueError):
            number = 0
        if url:
            urls.add(url)
        if repo and number:
            repo_prs.add((repo, number))
        if sha:
            shas.add(sha)
            if repo:
                repo_shas.add((repo, sha))
    return urls, repo_prs, shas, repo_shas


def is_duplicate(record: dict[str, Any], known: tuple[set[str], set[tuple[str, int]], set[str], set[tuple[str, str]]]) -> bool:
    urls, repo_prs, shas, repo_shas = known
    repo = record["repository"].lower()
    sha = record["commit_sha"].lower()
    return (
        record["github_url"].rstrip("/").lower() in urls
        or (repo, int(record["pr_number"])) in repo_prs
        or sha in shas
        or (repo, sha) in repo_shas
    )


def load_existing() -> list[dict[str, Any]]:
    if JSON_PATH.exists():
        data = load_json(JSON_PATH, [])
        return data if isinstance(data, list) else data.get("records", [])
    if CSV_PATH.exists():
        with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    return []


def write_outputs(records: list[dict[str, Any]], state: dict[str, Any]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    JSON_PATH.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    state["total_cases"] = len(records)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(records, state)


def write_report(records: list[dict[str, Any]], state: dict[str, Any]) -> None:
    languages = Counter(r.get("language") or "Unknown" for r in records)
    types = Counter(r.get("change_type") or "Unknown" for r in records)
    repos = Counter(r.get("repository") or "Unknown" for r in records)
    unique_repos = len({r.get("repository") for r in records if r.get("repository")})
    unique_commits = len({r.get("commit_sha") for r in records if r.get("commit_sha")})
    md = [
        "# PINOCCHIO GitHub Evaluation Input Manifest",
        "",
        "Merged status is recorded as provenance only. This manifest assigns no correctness or overfitting labels.",
        "",
        f"- Total cases: **{len(records)}**",
        f"- Unique repositories: **{unique_repos}**",
        f"- Unique commits: **{unique_commits}**",
        f"- Verification failures: **{state.get('verification_failures', 0)}**",
        f"- Duplicates removed: **{state.get('duplicates_removed', 0)}**",
        f"- Rate-limit events: **{state.get('rate_limit_events', 0)}**",
        f"- Cycles completed: **{state.get('cycles_completed', 0)}**",
        f"- Updated: `{state.get('updated_at', '')}`",
        "",
        "## Language distribution",
        "",
    ]
    md.extend(f"- {key}: {value}" for key, value in languages.most_common())
    md.extend(["", "## Change-type distribution", ""])
    md.extend(f"- {key}: {value}" for key, value in types.most_common())
    md.extend(["", "## Repository distribution (top 100)", ""])
    md.extend(f"- `{key}`: {value}" for key, value in repos.most_common(100))
    md.extend(["", "## Latest generated cases", "", "| ID | Repository | PR | Language | Type | Title |", "|---|---|---:|---|---|---|"])
    for row in records[-100:][::-1]:
        title = str(row.get("title", "")).replace("|", "\\|").replace("\n", " ")
        md.append(
            f"| {row.get('id', '')} | [{row.get('repository', '')}]({row.get('github_url', '')}) "
            f"| {row.get('pr_number', '')} | {row.get('language', '')} | {row.get('change_type', '')} | {title} |"
        )
    MD_PATH.write_text("\n".join(md) + "\n", encoding="utf-8")


def validate_files() -> list[str]:
    errors: list[str] = []
    records = load_existing()
    json_records = load_json(JSON_PATH, [])
    if not isinstance(json_records, list):
        errors.append("JSON manifest is not a list")
        json_records = []
    if len(records) != len(json_records):
        errors.append("CSV and JSON record counts differ")
    normalized_csv = [{key: str(value) for key, value in row.items()} for row in records]
    normalized_json = [{key: str(value) for key, value in row.items()} for row in json_records]
    if normalized_csv != normalized_json:
        errors.append("CSV and JSON records differ")
    ids, urls, repo_prs, shas = [], [], [], []
    for index, row in enumerate(records, 1):
        ids.append(str(row.get("id", "")))
        url = str(row.get("github_url", ""))
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or "/pull/" not in parsed.path:
            errors.append(f"Invalid PR URL at record {index}")
        if not row.get("commit_sha"):
            errors.append(f"Missing commit SHA at record {index}")
        if not row.get("verification_status", "").startswith("verified_"):
            errors.append(f"Unverified status at record {index}")
        urls.append(url.rstrip("/").lower())
        shas.append(str(row.get("commit_sha", "")).lower())
        repo_prs.append((str(row.get("repository", "")).lower(), str(row.get("pr_number", ""))))
    for name, values in (("IDs", ids), ("PR URLs", urls), ("repository + PR", repo_prs), ("commit SHAs", shas)):
        if len(values) != len(set(values)):
            errors.append(f"Duplicate {name}")
    state = load_json(STATE_PATH, {})
    if MD_PATH.exists():
        report = MD_PATH.read_text(encoding="utf-8")
        if f"Total cases: **{len(records)}**" not in report:
            errors.append("Markdown total does not match manifest")
    else:
        errors.append("Markdown report is missing")
    return errors


def collect(args: argparse.Namespace) -> None:
    records = load_existing()
    for idx, row in enumerate(records, 1):
        row.setdefault("id", f"ghpr-{idx:06d}")
    state = load_json(STATE_PATH, {})
    state.setdefault("verification_failures", 0)
    state.setdefault("duplicates_removed", 0)
    state.setdefault("rate_limit_events", 0)
    state.setdefault("cycles_completed", 0)
    api = GitHub(args.pause, args.retries)
    specs = make_query_specs()
    state.setdefault("next_query_index", 0)
    write_outputs(records, state)
    LOG.info("Resuming at %s verified cases; target=%s", len(records), args.target)

    while not STOP and len(records) < args.target:
        state["cycles_completed"] += 1
        cycle_new = 0
        start = int(state["next_query_index"]) % len(specs)
        query_count = 0
        LOG.info("Cycle %d begins (%d cases).", state["cycles_completed"], len(records))
        for offset in range(len(specs)):
            if (
                STOP
                or len(records) >= args.target
                or cycle_new >= args.batch_size
                or query_count >= args.queries_per_cycle
            ):
                break
            spec_index = (start + offset) % len(specs)
            spec = specs[spec_index]
            state["next_query_index"] = (spec_index + 1) % len(specs)
            query_count += 1
            try:
                candidates = query_candidates(api, spec, args.candidates_per_query)
            except RuntimeError as exc:
                LOG.warning("Search failed for %s/%s: %s", spec[0], spec[1], exc)
                state["verification_failures"] += 1
                continue
            random.shuffle(candidates)
            known = identities(records)
            for candidate in candidates:
                if STOP or cycle_new >= args.batch_size or len(records) >= args.target:
                    break
                try:
                    record = verify_candidate(api, candidate)
                except RuntimeError as exc:
                    LOG.warning("Verification failed: %s", exc)
                    state["verification_failures"] += 1
                    continue
                if record is None:
                    state["verification_failures"] += 1
                    continue
                if is_duplicate(record, known):
                    state["duplicates_removed"] += 1
                    continue
                record["id"] = f"ghpr-{len(records) + 1:06d}"
                records.append(record)
                known = identities(records)
                cycle_new += 1
                if cycle_new % 10 == 0:
                    LOG.info("Cycle additions: %d (total %d)", cycle_new, len(records))
            if query_count % args.checkpoint_queries == 0:
                state["rate_limit_events"] += api.rate_limit_events
                api.rate_limit_events = 0
                state["updated_at"] = datetime.now(UTC).isoformat()
                write_outputs(records, state)
        state["rate_limit_events"] += api.rate_limit_events
        api.rate_limit_events = 0
        state["updated_at"] = datetime.now(UTC).isoformat()
        write_outputs(records, state)
        LOG.info("Cycle complete: +%d; total=%d/%d", cycle_new, len(records), args.target)
        if len(records) >= args.target or STOP:
            break
        if args.max_cycles and state["cycles_completed"] >= args.max_cycles:
            break
        if cycle_new == 0:
            wait = max(args.interval, args.empty_cycle_wait)
        else:
            wait = args.interval
        LOG.info("Waiting %.0f seconds before next cycle.", wait)
        deadline = time.monotonic() + wait
        while not STOP and time.monotonic() < deadline:
            time.sleep(min(1, deadline - time.monotonic()))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=int, default=20_000)
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--interval", type=float, default=600, help="seconds between cycles")
    parser.add_argument("--empty-cycle-wait", type=float, default=1800)
    parser.add_argument("--pause", type=float, default=0.35, help="minimum pause between API requests")
    parser.add_argument("--retries", type=int, default=5)
    parser.add_argument("--candidates-per-query", type=int, default=30)
    parser.add_argument("--queries-per-cycle", type=int, default=50)
    parser.add_argument("--checkpoint-queries", type=int, default=3)
    parser.add_argument("--max-cycles", type=int, default=0, help="0 means continue until target or signal")
    parser.add_argument("--validate", action="store_true", help="validate existing local manifest files")
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = parse_args()
    if args.target < 1 or args.batch_size < 1 or args.pause < 0:
        LOG.error("target and batch-size must be positive; pause cannot be negative")
        return 2
    if args.validate:
        errors = validate_files()
        if errors:
            print("Validation errors:")
            print("\n".join(f"- {error}" for error in errors))
            return 1
        records = load_existing()
        print(f"Valid local manifest: {len(records)} cases")
        return 0
    signal.signal(signal.SIGINT, stop_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, stop_handler)
    collect(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
