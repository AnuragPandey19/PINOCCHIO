"""PINOCCHIO Mentor Demo — Steps 1–3 Complete Verification.

Runs three demonstration scenarios with a deliberately suspicious patch:
  1. Real LLM Run        → OpenRouter active, structured understanding
  2. Fallback Run         → No API key, deterministic analysis
  3. LLM-Pruning Run      → LLM-assisted context pruning enabled

Produces: context.md + OKF knowledge files for each scenario.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

# Ensure project is importable
project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root / "src"))
sys.path.insert(0, str(project_root / "research"))

from pinocchio_research.pipeline import prepare_context  # noqa: E402

DEMO_DIR = Path(__file__).resolve().parent
PATCH_FILE = DEMO_DIR / "suspicious_patch.diff"
REPO_DIR = DEMO_DIR / "toy_repo"
BUG_REPORT = DEMO_DIR / "bug_report.md"
TOKEN_BUDGET = 4000

SEPARATOR = "=" * 72


def run_scenario(
    name: str,
    output_dir: Path,
    *,
    api_key: str | None = None,
    enable_llm_pruning: bool = False,
) -> None:
    """Run one PINOCCHIO pipeline scenario and print results."""
    print(f"\n{SEPARATOR}")
    print(f"  SCENARIO: {name}")
    print(SEPARATOR)

    # Clean output dir
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    context_md = output_dir / "context.md"
    okf_dir = output_dir / "okf"

    bundle = prepare_context(
        patch=str(PATCH_FILE),
        repo_path=str(REPO_DIR),
        bug_report=str(BUG_REPORT),
        token_budget=TOKEN_BUDGET,
        output_path=context_md,
        okf_dir=okf_dir,
        llm_api_key=api_key,
        enable_llm_pruning=enable_llm_pruning,
    )

    rt = bundle.runtime_status
    of = bundle.overfitting_report

    # --- Runtime Status ---
    print(f"\n  {'LLM Status':.<30} {'ACTIVE' if rt.enabled else 'DISABLED'}")
    print(f"  {'Provider':.<30} {rt.provider}")
    print(f"  {'Requested Model':.<30} {rt.requested_model}")
    print(f"  {'Actual Model':.<30} {rt.actual_model}")
    print(f"  {'LLM Calls':.<30} {rt.calls_made}")
    print(f"  {'Successful Calls':.<30} {rt.successful_calls}")
    print(f"  {'Failed Calls':.<30} {rt.failed_calls}")
    print(f"  {'Fallback Used':.<30} {rt.fallback_used}")
    if rt.latency_ms > 0:
        print(f"  {'Latency':.<30} {rt.latency_ms:.1f}ms")
    if rt.last_error:
        print(f"  {'Last Error':.<30} {rt.last_error[:60]}")

    # --- LLM Pruning ---
    print(f"\n  {'LLM Pruning':.<30} "
          f"{'ENABLED' if rt.llm_pruning_enabled else 'DISABLED'}")
    if rt.llm_pruning_enabled:
        print(f"  {'LLM Pruning Calls':.<30} {rt.llm_pruning_calls}")
        print(f"  {'LLM Pruning Fallback':.<30} {rt.llm_pruning_fallback}")

    # --- Step 1: Patch Understanding ---
    u = bundle.understanding
    print("\n  --- Step 1: Patch Understanding ---")
    print(f"  Intent: {u.intent}")
    print(f"  Changed Behavior: {u.changed_behavior}")
    print(f"  Affected Symbols: {u.affected_symbols}")
    print(f"  Understanding Confidence: {u.confidence:.0%}")

    # --- Step 2: Retrieval ---
    print("\n  --- Step 2: RAG Retrieval ---")
    print(f"  {'Chunks Retrieved':.<30} {len(bundle.selected_chunks)}")
    for c in bundle.selected_chunks:
        prot = " [PROTECTED]" if c.protected else ""
        print(f"    - {c.chunk_id} ({c.chunk.file}:{c.chunk.start_line}"
              f"-{c.chunk.end_line}) RRF={c.rrf_score:.4f}{prot}")

    # --- Step 3: Pruning ---
    pr = bundle.pruning_report
    print("\n  --- Step 3: Pruning ---")
    print(f"  {'Tokens Before':.<30} {pr.tokens_before}")
    print(f"  {'Tokens After':.<30} {pr.tokens_after}")
    print(f"  {'Chunks Before':.<30} {pr.chunks_before}")
    print(f"  {'Chunks After':.<30} {pr.chunks_after}")
    print(f"  {'Protected Kept':.<30} {pr.protected_chunks_kept}")
    print(f"  {'Budget':.<30} {pr.max_budget}")

    # --- Overfitting Signals ---
    print("\n  --- Overfitting Detection ---")
    if of:
        print(f"  {'Score':.<30} {of.overfitting_score:.2f}")
        print(f"  {'Suspicious':.<30} {of.is_suspicious}")
        print(f"  {'Signals':.<30} {len(of.signals)}")
        for sig in of.signals:
            print(f"    [{sig.signal_type}] severity={sig.severity:.2f}")
            print(f"      {sig.snippet}")
            print(f"      -> {sig.explanation}")
    else:
        print("  No overfitting analysis available.")

    # --- Artifacts ---
    print("\n  --- Generated Artifacts ---")
    print(f"  context.md: {context_md} ({context_md.stat().st_size} bytes)")
    if okf_dir.exists():
        for f in sorted(okf_dir.iterdir()):
            print(f"  okf/{f.name}: {f.stat().st_size} bytes")

    print("\n  [BOUNDARY] Steps 1-3 complete.")
    print("  Overfitting evidence exposed; final verdict/evidence jury")
    print("  will be implemented in the next phase (Step 4).")
    print(SEPARATOR)


def main() -> None:
    print("\n" + SEPARATOR)
    print("  PINOCCHIO — Steps 1-3 Mentor Demonstration")
    print("  Deliberately Suspicious Patch: solve_quadratic()")
    print("  Hardcoded test-specific branches and constant returns")
    print(SEPARATOR)

    # Read API key from env (never print it)
    api_key = os.environ.get("OPENROUTER_API_KEY")

    # ── Demo 1: Real LLM Run ──
    if api_key:
        run_scenario(
            "1. REAL LLM RUN (OpenRouter)",
            DEMO_DIR / "output_llm",
            api_key=api_key,
        )
    else:
        print("\n  [SKIP] Demo 1: No OPENROUTER_API_KEY found in env.")
        print("  Set it to run the live LLM demonstration.\n")

    # ── Demo 2: Fallback Run (no key) ──
    # Temporarily clear ALL LLM env vars so the pipeline truly has no key
    llm_env_vars = [
        "OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY",
        "GOOGLE_API_KEY", "OPENAI_API_KEY", "LLM_API_KEY",
    ]
    saved_env = {k: os.environ.pop(k) for k in llm_env_vars if k in os.environ}

    run_scenario(
        "2. FALLBACK RUN (No API Key — Deterministic Only)",
        DEMO_DIR / "output_fallback",
        api_key=None,
    )

    # Restore env vars for Demo 3
    os.environ.update(saved_env)

    # ── Demo 3: LLM-Pruning Run ──
    if api_key:
        run_scenario(
            "3. LLM-PRUNING RUN (OpenRouter + LLM Pruning Enabled)",
            DEMO_DIR / "output_llm_pruning",
            api_key=api_key,
            enable_llm_pruning=True,
        )
    else:
        print("\n  [SKIP] Demo 3: No OPENROUTER_API_KEY for LLM pruning.")

    print(f"\n{SEPARATOR}")
    print("  DEMONSTRATION COMPLETE")
    print(f"{SEPARATOR}\n")


if __name__ == "__main__":
    main()
