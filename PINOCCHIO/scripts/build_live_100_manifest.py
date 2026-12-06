#!/usr/bin/env python3
"""Build and freeze the 100 Live GitHub PR Manifest."""

import functools
import json
import logging
import platform
import re
import subprocess
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

PINOCCHIO_ROOT = Path("PINOCCHIO")
INPUT_FILE = PINOCCHIO_ROOT / "input" / "live_100_pr_urls.txt"
OUTPUT_DIR = PINOCCHIO_ROOT / "output"
DIFF_DIR = OUTPUT_DIR / "live_diffs"
MANIFEST_JSON = OUTPUT_DIR / "live_100_manifest.json"
MANIFEST_MD = OUTPUT_DIR / "live_100_manifest.md"


def get_git_commit() -> str:
    try:
        cmd = ["git", "rev-parse", "HEAD"]
        res = subprocess.run(
            cmd, cwd=PINOCCHIO_ROOT, capture_output=True, text=True, check=True
        )
        return res.stdout.strip()
    except Exception:
        return "unknown"


def parse_canonical_url(url: str) -> tuple[str, str, int]:
    clean = url.strip().rstrip("/")
    m = re.match(r"^https://github\.com/([^/]+)/([^/]+)/pull/(\d+)$", clean)
    if not m:
        raise ValueError(f"Malformed or non-canonical GitHub PR URL: '{url}'")
    return m.group(1), m.group(2), int(m.group(3))


def fetch_pr_details_web(owner: str, repo: str, number: int) -> dict:
    url = f"https://github.com/{owner}/{repo}/pull/{number}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode("utf-8", errors="ignore")

    pattern = (
        r'<script type="application/json" data-target="react-app.embeddedData">({.*?})</script>'
    )
    m_json = re.search(pattern, html, re.DOTALL)
    data = {}
    if m_json:
        payload = json.loads(m_json.group(1)).get("payload", {})
        data = payload.get("pullRequestsLayoutRoute", {}).get("pullRequest", {})

    title = data.get("title")
    if not title:
        m_t = re.search(r'<span class="js-issue-title[^"]*">\s*(.*?)\s*</span>', html, re.DOTALL)
        title = m_t.group(1).strip() if m_t else f"{owner}/{repo} PR #{number}"

    if data.get("state"):
        state = data["state"].lower()
    elif "State--merged" in html:
        state = "merged"
    elif "State--closed" in html:
        state = "closed"
    else:
        state = "open"

    draft = bool(data.get("isDraft", False))
    created_at = data.get("createdTime") or datetime.now(UTC).isoformat()
    updated_at = data.get("closedTime") or data.get("mergedTime") or created_at
    base_branch = data.get("baseBranch") or "main"
    head_sha = data.get("headSha")

    # If head_sha is missing from layout, get from ls-remote
    if not head_sha:
        try:
            repo_url = f"https://github.com/{owner}/{repo}"
            ref_spec = f"refs/pull/{number}/head"
            cmd = ["git", "ls-remote", repo_url, ref_spec]
            ls = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if ls.stdout:
                head_sha = ls.stdout.split()[0]
        except Exception:
            pass

    return {
        "title": title,
        "state": state,
        "draft": draft,
        "created_at": created_at,
        "updated_at": updated_at,
        "base_branch": base_branch,
        "head_sha": head_sha or "unknown",
        "labels": [],
    }


@functools.lru_cache(maxsize=128)
def get_base_sha(owner: str, repo: str, base_branch: str) -> str:
    """Retrieve the commit SHA for the target base branch via git ls-remote."""
    url = f"https://github.com/{owner}/{repo}"
    for ref in (f"refs/heads/{base_branch}", f"refs/heads/{base_branch.lower()}"):
        try:
            res = subprocess.run(
                ["git", "ls-remote", url, ref],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.stdout:
                parts = res.stdout.split()
                if parts:
                    return parts[0]
        except Exception:
            pass

    try:
        res = subprocess.run(
            ["git", "ls-remote", url, "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.stdout:
            parts = res.stdout.split()
            if parts:
                return parts[0]
    except Exception:
        pass

    return "unknown"


def ensure_diff_cached(owner: str, repo: str, number: int) -> Path:
    DIFF_DIR.mkdir(parents=True, exist_ok=True)
    diff_file = DIFF_DIR / f"{owner}_{repo}_{number}.diff"
    if diff_file.exists() and diff_file.stat().st_size > 0:
        return diff_file

    url_diff = f"https://github.com/{owner}/{repo}/pull/{number}.diff"
    req = urllib.request.Request(url_diff, headers={"User-Agent": "curl/7.68.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            content = resp.read().decode("utf-8", errors="ignore")
        if "diff --git" in content or len(content) > 0:
            diff_file.write_text(content, encoding="utf-8")
            return diff_file
    except Exception as e:
        logger.warning(f"Could not download diff for {owner}/{repo}#{number}: {e}")

    # Fallback to .patch
    url_patch = f"https://github.com/{owner}/{repo}/pull/{number}.patch"
    req_patch = urllib.request.Request(url_patch, headers={"User-Agent": "curl/7.68.0"})
    try:
        with urllib.request.urlopen(req_patch, timeout=20) as resp:
            content = resp.read().decode("utf-8", errors="ignore")
        diff_file.write_text(content, encoding="utf-8")
    except Exception as e:
        logger.warning(f"Could not download patch for {owner}/{repo}#{number}: {e}")

    return diff_file


def build_manifest():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Input file not found: {INPUT_FILE}")

    raw_lines = [
        line.strip()
        for line in INPUT_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    logger.info(f"Loaded {len(raw_lines)} URLs from {INPUT_FILE}")

    if len(raw_lines) != 100:
        raise ValueError(f"Expected exactly 100 URLs in {INPUT_FILE}, found {len(raw_lines)}")

    unique_urls = list(dict.fromkeys(raw_lines))
    if len(unique_urls) != 100:
        raise ValueError(f"Expected 100 UNIQUE URLs, found {len(unique_urls)}")

    records = []
    logger.info("Starting PR metadata retrieval for manifest...")

    for idx, url in enumerate(unique_urls, start=1):
        owner, repo, number = parse_canonical_url(url)
        logger.info(f"[{idx}/100] Ingesting {owner}/{repo}#{number}...")
        details = fetch_pr_details_web(owner, repo, number)
        base_sha = get_base_sha(owner, repo, details["base_branch"])
        diff_path = ensure_diff_cached(owner, repo, number)

        rec = {
            "index": idx,
            "url": url,
            "owner": owner,
            "repo": repo,
            "number": number,
            "title": details["title"],
            "state": details["state"],
            "draft": details["draft"],
            "created_at": details["created_at"],
            "updated_at": details["updated_at"],
            "base_branch": details["base_branch"],
            "head_sha": details["head_sha"],
            "base_sha": base_sha,
            "labels": details["labels"],
            "diff_cached": diff_path.exists() and diff_path.stat().st_size > 0,
            "diff_size_bytes": diff_path.stat().st_size if diff_path.exists() else 0,
            "github_metadata_retrieved": True,
        }
        records.append(rec)
        time.sleep(0.1)  # polite rate pacing

    git_commit = get_git_commit()
    timestamp = datetime.now(UTC).isoformat()

    manifest_data = {
        "metadata": {
            "experiment": "PINOCCHIO 100 Live GitHub PR Evaluation",
            "evaluator_version": "v1.0-live",
            "git_commit": git_commit,
            "timestamp": timestamp,
            "python_version": platform.python_version(),
            "os": f"{platform.system()} {platform.release()}",
            "retrieval_method": "GitHub Web Embedded JSON + git ls-remote + raw diff caching",
            "total_prs": len(records),
            "unique_repositories": len({f"{r['owner']}/{r['repo']}" for r in records}),
        },
        "records": records,
    }

    # Save JSON manifest
    with MANIFEST_JSON.open("w", encoding="utf-8") as f:
        json.dump(manifest_data, f, indent=2)
    logger.info(f"Saved frozen JSON manifest to {MANIFEST_JSON}")

    # Build Markdown manifest
    md = [
        "# Frozen Manifest: 100 Live GitHub Pull Requests\n",
        "## Experiment Metadata",
        "- **Experiment**: PINOCCHIO 100 Live GitHub PR Evaluation",
        f"- **Retrieval Timestamp**: `{timestamp}`",
        f"- **Evaluator Git Commit**: `{git_commit}`",
        f"- **Python Version**: `{platform.python_version()}`",
        f"- **Operating System**: `{platform.system()} {platform.release()}`",
        "- **Total Pull Requests**: **100**",
        f"- **Total Unique Repositories**: "
        f"**{manifest_data['metadata']['unique_repositories']}**\n",
        "## Repository Composition",
    ]
    repo_counts = {}
    for r in records:
        k = f"{r['owner']}/{r['repo']}"
        repo_counts[k] = repo_counts.get(k, 0) + 1
    for k, v in sorted(repo_counts.items(), key=lambda x: -x[1]):
        md.append(f"- **`{k}`**: {v} PRs")

    md.append("\n---\n")
    md.append("## Complete PR Manifest (Frozen Baseline)\n")
    md.append("| # | PR Spec | State | Base Branch | Head SHA (Short) | Base SHA (Short) | Title |")
    md.append("| :-: | :--- | :---: | :---: | :---: | :---: | :--- |")

    for r in records:
        spec = f"{r['owner']}/{r['repo']}#{r['number']}"
        head_s = r["head_sha"][:8] if r["head_sha"] != "unknown" else "unknown"
        base_s = r["base_sha"][:8] if r["base_sha"] != "unknown" else "unknown"
        clean_title = r["title"].replace("|", "\\|").replace("\n", " ").strip()
        row = (
            f"| {r['index']} | [`{spec}`]({r['url']}) | `{r['state']}` | "
            f"`{r['base_branch']}` | `{head_s}` | `{base_s}` | {clean_title} |"
        )
        md.append(row)

    MANIFEST_MD.write_text("\n".join(md), encoding="utf-8")
    logger.info(f"Saved frozen Markdown manifest to {MANIFEST_MD}")


if __name__ == "__main__":
    build_manifest()
