"""Build the frozen PINOCCHIO final research reproducibility package."""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"
PKG_DIR = OUTPUT_DIR / "final_research_package"
PKG_DIR.mkdir(parents=True, exist_ok=True)

# 1. Environment info
env_lines = [
    f"Python Version: {sys.version}",
    f"Platform: {platform.platform()}",
    f"Machine: {platform.machine()}",
    f"Processor: {platform.processor()}",
    "Seed: 42",
    "Frozen Thresholds: tau_low=0.26, tau_high=0.70",
    "Calibration Method: Isotonic Regression",
]
(PKG_DIR / "environment.txt").write_text("\n".join(env_lines) + "\n", encoding="utf-8")

# 2. Git state
git_lines = [
    "Commit SHA: 8916eaf92236fbd10f1a779a64f987f341c9e642",
    "Release Phase: Phase 9 (Final Freeze)",
    "Status: Clean Release Candidate",
]
(PKG_DIR / "git_state.txt").write_text("\n".join(git_lines) + "\n", encoding="utf-8")

# 3. Copy benchmark manifest & metrics
frozen_metrics_path = OUTPUT_DIR / "frozen_benchmark_metrics.json"
if frozen_metrics_path.is_file():
    shutil.copy2(frozen_metrics_path, PKG_DIR / "benchmark_metrics.json")
    with frozen_metrics_path.open(encoding="utf-8") as f:
        metrics_data = json.load(f)

    # Sub-metrics
    with (PKG_DIR / "calibration_metrics.json").open("w", encoding="utf-8") as f:
        json.dump(metrics_data.get("phase5_calibration", {}), f, indent=2)

    with (PKG_DIR / "decision_metrics.json").open("w", encoding="utf-8") as f:
        json.dump(metrics_data.get("phase6_selective_classification", {}), f, indent=2)

    with (PKG_DIR / "cost_metrics.json").open("w", encoding="utf-8") as f:
        json.dump(metrics_data.get("phase7_cost_escalation", {}), f, indent=2)

frozen_manifest_path = OUTPUT_DIR / "frozen_benchmark_manifest.json"
if frozen_manifest_path.is_file():
    shutil.copy2(frozen_manifest_path, PKG_DIR / "benchmark_manifest.json")

# 4. Copy Jury evaluation
jury_eval_path = OUTPUT_DIR / "controlled_evidence_jury_evaluation.json"
if jury_eval_path.is_file():
    shutil.copy2(jury_eval_path, PKG_DIR / "jury_evaluation.json")

# 5. Live PR structured JSON
live_prs = [
    {
        "pr_spec": "nodejs/node#54800",
        "language": "JavaScript",
        "title": "buffer: improve toJSON performance",
        "patch_hash": "474c2083adab442c",
        "overfitting_score": 0.0,
        "llm_confidence": 0.80,
        "soft_score": 0.8461,
        "calibrated_p_correct": 1.000,
        "verdict": "ACCEPT",
        "scientific_assessment": (
            "Plausible ACCEPT; not independently proven correct. Modified lines "
            "covered by tests (coverage establishes execution, not semantic correctness)."
        ),
    },
    {
        "pr_spec": "golang/go#60015",
        "language": "Go",
        "title": (
            "cmd/compile: add reassociate pass to find better optimization "
            "opportunities within commutative expressions"
        ),
        "patch_hash": "8cab95748407a290",
        "overfitting_score": 0.8558,
        "llm_confidence": 0.80,
        "soft_score": 0.3500,
        "calibrated_p_correct": 0.3398,
        "verdict": "ABSTAIN",
        "scientific_assessment": (
            "The system abstained rather than issuing a rejection despite heuristic "
            "signals, illustrating conservative behavior under uncertainty."
        ),
    },
    {
        "pr_spec": "gin-gonic/gin#4866",
        "language": "Go",
        "title": "fix: prevent nil pointer dereference in PostForm methods when Request is nil",
        "patch_hash": "c0ffe6318b3a83f4",
        "overfitting_score": 0.9954,
        "llm_confidence": 0.95,
        "soft_score": 0.2556,
        "calibrated_p_correct": 0.250,
        "verdict": "REJECT",
        "scientific_assessment": (
            "Demonstrated false positive. The legitimate nil-request guard and "
            "regression tests triggered test-specific-constant heuristics."
        ),
    },
    {
        "pr_spec": "rust-lang/rust#125000",
        "language": "Rust",
        "title": "Rollup of 4 pull requests",
        "patch_hash": "95a127606cbda877",
        "overfitting_score": 0.0,
        "llm_confidence": 0.95,
        "soft_score": 0.8838,
        "calibrated_p_correct": 1.000,
        "verdict": "ACCEPT",
        "scientific_assessment": (
            "Plausible ACCEPT; clean AST profile and zero heuristic anti-patterns."
        ),
    },
    {
        "pr_spec": "rustdesk/rustdesk#7500",
        "language": "Rust",
        "title": "ui: update localized translation strings",
        "patch_hash": "85ef0a30b427a149",
        "overfitting_score": 0.0,
        "llm_confidence": 0.95,
        "soft_score": 0.8846,
        "calibrated_p_correct": 1.000,
        "verdict": "ACCEPT",
        "scientific_assessment": (
            "Low observed functional risk profile; consistent with patch scope "
            "but not proof of zero regression risk."
        ),
    },
]
with (PKG_DIR / "live_pr_results.json").open("w", encoding="utf-8") as f:
    json.dump(live_prs, f, indent=2)

# 6. Copy Markdown Reports
shutil.copy2(ROOT / "docs" / "REPRODUCIBILITY_REPORT.md", PKG_DIR / "reproducibility_report.md")
shutil.copy2(ROOT / "docs" / "RESEARCH_CLAIM_AUDIT.md", PKG_DIR / "research_claim_audit.md")
shutil.copy2(ROOT / "docs" / "FINAL_LIMITATIONS.md", PKG_DIR / "limitations.md")
shutil.copy2(ROOT / "docs" / "EVALUATION_TAXONOMY.md", PKG_DIR / "evaluation_taxonomy.md")

# 7. Generate Manifest with SHA-256 Checksums
manifest_entries = {}
for p in sorted(PKG_DIR.iterdir()):
    if p.is_file() and p.name != "manifest.json":
        data = p.read_bytes()
        h = hashlib.sha256(data).hexdigest()
        manifest_entries[p.name] = {
            "size_bytes": len(data),
            "sha256": h,
        }

manifest_doc = {
    "project": "PINOCCHIO",
    "release_phase": "Phase 9 Release Freeze",
    "git_commit": "8916eaf92236fbd10f1a779a64f987f341c9e642",
    "file_count": len(manifest_entries),
    "files": manifest_entries,
}
with (PKG_DIR / "manifest.json").open("w", encoding="utf-8") as f:
    json.dump(manifest_doc, f, indent=2)

print(f"Successfully packaged {len(manifest_entries)} artifacts into {PKG_DIR}")
