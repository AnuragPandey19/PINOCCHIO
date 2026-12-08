r"""Step 6, part 1: choose and freeze the patches. No model is called here.

    python research/scripts/step6_freeze.py --zip ..\PINOCCHIO_v3\PINOCCHIO\data\Multi_Benchmarks.zip

Design (decided 8 Dec 2026, option "B"):
* Defects4J Lang and Math patches made by repair tools ("apr" only; most correct patches in the
  archive are human fixes and every overfitting one is a tool's, so mixing them would partly
  measure "human vs tool").
* Normalised exactly as in v3. Texts stored under several names are kept once; texts that carry
  BOTH labels are dropped.
* Each patch is placed in real buggy source (Defects4J's buggy commit, downloaded from GitHub)
  and rebuilt as one standard diff (v4_measure/locate.py). A correct patch must fit its own bug.
  The archive's bug numbers are unreliable for overfitting patches (the same NumberUtils patch is
  filed under Lang 6, 7 and 10), so an overfitting patch that does not fit its own bug is placed
  in the nearest bug version (same project, within MAX_DISTANCE) where it fits exactly once.
* 15 correct + 15 overfitting, drawn in a fixed random order (seed 2026). Not paired by bug.
Everything, including every patch that was tried and why it was skipped, goes into the manifest.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import re
import sys
import tarfile
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "src"))
sys.path.insert(0, str(ROOT))

from pinocchio_research.benchmark.dataset import load_patches  # noqa: E402
from pinocchio_research.v4_measure.locate import LocateError, rebuild, source_files  # noqa: E402

PROJECTS = {"Lang": "apache/commons-lang", "Math": "apache/commons-math"}
SEED, PER_LABEL, MAX_DISTANCE = 2026, 15, 10
BUGS_CSV = "https://raw.githubusercontent.com/rjust/defects4j/master/framework/projects/{p}/active-bugs.csv"
TARBALL = "https://codeload.github.com/{repo}/tar.gz/{sha}"


def buggy_commits(project: str) -> dict[int, str]:
    text = urllib.request.urlopen(BUGS_CSV.format(p=project), timeout=60).read().decode()
    return {int(r["bug.id"]): r["revision.id.buggy"] for r in csv.DictReader(io.StringIO(text))}


class Sources:
    """Buggy source trees, downloaded once and cached on disk."""

    def __init__(self, cache: Path, commits: dict[str, dict[int, str]]) -> None:
        self.cache, self.commits, self.loaded = cache, commits, {}

    def files(self, project: str, bug: int) -> dict[str, str]:
        key = (project, bug)
        if key not in self.loaded:
            target = self.cache / f"{project}_{bug}"
            if not target.exists():
                data = urllib.request.urlopen(TARBALL.format(repo=PROJECTS[project], sha=self.commits[project][bug]),
                                              timeout=300).read()
                target.mkdir(parents=True)
                with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                    for m in tar.getmembers():
                        parts = m.name.split("/", 1)
                        if m.isfile() and len(parts) == 2 and parts[1].endswith(".java") and ".." not in parts[1]:
                            dest = target / parts[1]
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            dest.write_bytes(tar.extractfile(m).read())
            self.loaded[key] = source_files(target)
        return self.loaded[key]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--cache", default=str(ROOT / "experiments" / "v4_step6" / "sources_cache"))
    ap.add_argument("--out", default=str(ROOT / "experiments" / "v4_step6" / "manifest.json"))
    args = ap.parse_args()

    zip_path = Path(args.zip)
    patches, _ = load_patches(zip_path)
    commits = {p: buggy_commits(p) for p in PROJECTS}
    pool = []
    for p in patches:
        m = re.search(r"patch_(Lang|Math)_(\d+)_", p.patch_id)
        if p.benchmark == "Defects4j" and p.origin == "apr" and m and int(m.group(2)) in commits[m.group(1)]:
            pool.append((p, m.group(1), int(m.group(2))))
    labels_by_text = defaultdict(set)
    for p, _, _ in pool:
        labels_by_text[p.sha256].add(p.label)
    seen, distinct = set(), []
    for item in sorted(pool, key=lambda t: t[0].patch_id):
        sha = item[0].sha256
        if len(labels_by_text[sha]) == 1 and sha not in seen:
            seen.add(sha)
            distinct.append(item)

    rng = random.Random(SEED)
    sources = Sources(Path(args.cache), commits)
    chosen, tried = [], []
    for label in ("correct", "overfitting"):
        order = [t for t in distinct if t[0].label == label]
        rng.shuffle(order)
        picked = 0
        for p, project, bug in order:
            if picked == PER_LABEL:
                break
            bases = [bug]
            if label == "overfitting":
                others = sorted((b for b in commits[project] if b != bug and abs(b - bug) <= MAX_DISTANCE),
                                key=lambda b: (abs(b - bug), b))
                bases += others
            outcome = {"patch_id": p.patch_id, "label": label, "project": project, "labelled_bug": bug}
            for b in bases:
                try:
                    diff = rebuild(p.text, sources.files(project, b))
                except LocateError as exc:
                    outcome.setdefault("not_placed", []).append(f"bug {b}: {exc}")
                    continue
                outcome.update(base_bug=b, placed=True)
                chosen.append({
                    "patch_id": p.patch_id, "label": label, "project": project, "repo": PROJECTS[project],
                    "labelled_bug": bug, "base_bug": b, "base_commit": commits[project][b],
                    "placed_in_own_bug": b == bug, "normalised_sha256": p.sha256,
                    "diff_sha256": hashlib.sha256(diff.encode()).hexdigest(), "diff": diff,
                })
                picked += 1
                break
            outcome.setdefault("placed", False)
            tried.append(outcome)

    manifest = {
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "design": __doc__,
        "seed": SEED, "per_label": PER_LABEL, "max_distance": MAX_DISTANCE,
        "source_zip": zip_path.name, "source_zip_sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(),
        "pool": {"apr_lang_math": len(pool), "distinct_single_label": len(distinct),
                 "dropped_conflicting_label_texts": sum(1 for s in labels_by_text.values() if len(s) > 1)},
        "chosen_counts": dict(Counter(c["label"] for c in chosen)),
        "placed_in_own_bug": {f"{lab}/own_bug={own}": n
                              for (lab, own), n in Counter((c["label"], c["placed_in_own_bug"]) for c in chosen).items()},
        "tried": tried,
        "patches": chosen,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("pool", "chosen_counts", "placed_in_own_bug")}, indent=1))
    print("tried:", len(tried), "->", out)


if __name__ == "__main__":
    main()
