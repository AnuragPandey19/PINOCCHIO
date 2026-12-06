"""Command-Line Interface (CLI) for Token Optimizer Developer Testing Edition.

Provides independent terminal commands for system diagnostics, file optimization,
automated test running, benchmark reproduction, reporting, and web UI launching.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import token_optimizer
from token_optimizer import (
    OptimizationOutcome,
    OptimizationStatus,
    OptimizerConfiguration,
    TokenOptimizer,
    __version__,
    estimate_tokens,
)
from token_optimizer.adapters.parser_registry import get_global_registry


def print_banner() -> None:
    """Prints standard CLI branding header."""
    print(f"Token Optimizer Developer Edition [v{__version__}]")
    print(f"Python {platform.python_version()} on {platform.system()} ({platform.machine()})")
    print("-" * 65)


def cmd_version(args: argparse.Namespace) -> int:
    """Displays version and system platform information."""
    print(f"token-optimizer version {__version__}")
    print(f"Python {sys.version.split()[0]} ({sys.executable})")
    print(f"Platform: {platform.platform()}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    """Performs deep environment diagnostic and reports optional feature support."""
    print_banner()
    print("Running Token Optimizer Doctor diagnostics...\n")

    checks: List[Tuple[str, str, bool, str]] = []

    # 1. Python version
    py_ok = sys.version_info >= (3, 9)
    checks.append((
        "Python Runtime >= 3.9",
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        py_ok,
        "PASS" if py_ok else "FAIL: Python 3.9+ required",
    ))

    # 2. Standard library modules
    stdlib_modules = ["ast", "dataclasses", "enum", "math", "re", "pathlib", "json"]
    stdlib_missing = []
    for mod in stdlib_modules:
        try:
            __import__(mod)
        except ImportError:
            stdlib_missing.append(mod)
    checks.append((
        "Standard Library Core",
        ", ".join(stdlib_modules),
        len(stdlib_missing) == 0,
        "PASS" if not stdlib_missing else f"FAIL: Missing {stdlib_missing}",
    ))

    # 3. Tiktoken optional accelerator
    try:
        import tiktoken
        tik_ok = True
        tik_ver = getattr(tiktoken, "__version__", "installed")
    except ImportError:
        tik_ok = False
        tik_ver = "Not installed (heuristic fallback active)"
    checks.append((
        "Fast BPE Tokenizer (tiktoken)",
        tik_ver,
        True,  # Optional
        "AVAILABLE" if tik_ok else "OPTIONAL (Calibrated regex fallback active)",
    ))

    # 4. Tree-Sitter core
    try:
        import tree_sitter
        ts_ok = True
        ts_ver = getattr(tree_sitter, "__version__", "installed")
    except ImportError:
        ts_ok = False
        ts_ver = "Not installed"
    checks.append((
        "Tree-Sitter Multi-Language Core",
        ts_ver,
        True,
        "AVAILABLE" if ts_ok else "OPTIONAL (Python AST fully functional)",
    ))

    # 5. Tree-Sitter grammars
    grammars = {
        "Python": "tree_sitter_python",
        "JavaScript": "tree_sitter_javascript",
        "TypeScript": "tree_sitter_typescript",
        "Java": "tree_sitter_java",
        "C": "tree_sitter_c",
        "C++": "tree_sitter_cpp",
    }
    avail_grammars = []
    for name, pkg in grammars.items():
        try:
            __import__(pkg)
            avail_grammars.append(name)
        except ImportError:
            pass
    checks.append((
        "Tree-Sitter Grammars",
        ", ".join(avail_grammars) if avail_grammars else "None installed",
        True,
        f"{len(avail_grammars)}/{len(grammars)} grammars active",
    ))

    # 6. Web App Dependencies
    try:
        import fastapi
        import uvicorn
        web_ok = True
        web_info = f"FastAPI {fastapi.__version__}, Uvicorn {uvicorn.__version__}"
    except ImportError:
        web_ok = False
        web_info = "Not installed (install via .[app] or .[full])"
    checks.append((
        "Web Testing Interface (FastAPI/Uvicorn)",
        web_info,
        True,
        "AVAILABLE" if web_ok else "OPTIONAL",
    ))

    # 7. Optimizer facade initialization
    try:
        opt = TokenOptimizer()
        init_ok = True
        init_msg = "Initialized successfully with zero external dependencies"
    except Exception as ex:
        init_ok = False
        init_msg = f"FAILED: {ex}"
    checks.append((
        "TokenOptimizer Facade Initialization",
        init_msg,
        init_ok,
        "PASS" if init_ok else "FAIL",
    ))

    # Format table
    col1_w = 42
    col2_w = 40
    print(f"{'Component':<{col1_w}} {'Status':<12} {'Details'}")
    print("-" * 85)
    for name, details, ok, status in checks:
        status_str = f"[OK] {status}" if ok and "FAIL" not in status else f"[!] {status}"
        print(f"{name:<{col1_w}} {status_str:<20} {details}")

    print("-" * 85)
    if not init_ok:
        print("\nDIAGNOSTIC VERDICT: CRITICAL ERROR — Optimizer failed to initialize.")
        return 1
    elif not ts_ok:
        print("\nDIAGNOSTIC VERDICT: HEALTHY (Minimal Standard Library Mode).")
        print("Tip: Install optional grammars via `pip install -e .[treesitter]` or `.[full]`.")
        return 0
    else:
        print("\nDIAGNOSTIC VERDICT: FULLY EQUIPPED (All optional features active).")
        return 0


def cmd_optimize(args: argparse.Namespace) -> int:
    """Optimizes a source file, folder, or custom input against a token budget."""
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: Input path '{args.input}' not found.", file=sys.stderr)
        return 1

    budget = args.budget
    config_name = args.config.upper()
    try:
        config = OptimizerConfiguration[config_name]
    except KeyError:
        print(f"Error: Invalid configuration '{args.config}'. Choose from: CONFIG_A, CONFIG_B, CONFIG_C, CONFIG_D, CONFIG_E.", file=sys.stderr)
        return 1

    diff_text = ""
    if args.diff:
        diff_path = Path(args.diff)
        if diff_path.exists():
            diff_text = diff_path.read_text(encoding="utf-8", errors="replace")
        else:
            diff_text = args.diff

    # Read files
    repo_files: Dict[str, str] = {}
    if input_path.is_file():
        repo_files[input_path.name] = input_path.read_text(encoding="utf-8", errors="replace")
    elif input_path.is_dir():
        for root, _, files in os.walk(input_path):
            for f in files:
                f_path = Path(root) / f
                if f_path.suffix.lower() in (".py", ".js", ".ts", ".tsx", ".java", ".c", ".cpp", ".h", ".hpp"):
                    rel = str(f_path.relative_to(input_path)).replace("\\", "/")
                    repo_files[rel] = f_path.read_text(encoding="utf-8", errors="replace")

    if not repo_files:
        print("Error: No source files found to optimize.", file=sys.stderr)
        return 1

    optimizer = TokenOptimizer(default_budget=budget, default_config=config)
    t0 = time.perf_counter()
    res = optimizer.optimize_files(
        repo_files=repo_files,
        patch_diff=diff_text,
        token_budget=budget,
        config=config,
        language=args.language,
    )
    duration_ms = (time.perf_counter() - t0) * 1000

    # Build report dict
    orig_tok = res.input_tokens_raw
    ret_tok = res.context_tokens_retained
    savings = orig_tok - ret_tok
    status_str = res.optimization_status.value if hasattr(res.optimization_status, "value") else str(res.optimization_status)

    report = {
        "package_version": __version__,
        "input_path": str(input_path),
        "files_analyzed": len(repo_files),
        "configuration": config.value,
        "requested_budget": budget,
        "effective_budget": res.effective_budget,
        "retained_tokens": ret_tok,
        "original_tokens": orig_tok,
        "token_savings": savings,
        "overflow_tokens": res.overflow_tokens,
        "status": status_str,
        "is_compliant": res.is_compliant,
        "selected_chunks_count": len(res.selected_chunks),
        "excluded_chunks_count": len(res.excluded_chunks),
        "runtime_ms": round(duration_ms, 2),
    }

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if out_path.suffix.lower() == ".json":
            out_data = {
                "metadata": report,
                "serialized_markdown": res.serialized_markdown,
                "selected_chunks": [
                    {
                        "chunk_id": getattr(c, "chunk_id", str(idx)),
                        "file_path": getattr(c, "file_path", ""),
                        "symbol_name": getattr(c, "symbol_name", ""),
                        "tokens": getattr(c, "tokens", 0),
                        "category": str(getattr(c, "category", "")),
                        "is_protected": getattr(c, "is_protected", False),
                    }
                    for idx, c in enumerate(res.selected_chunks)
                ],
            }
            out_path.write_text(json.dumps(out_data, indent=2), encoding="utf-8")
        elif out_path.suffix.lower() == ".md":
            md_content = f"# Token Optimization Report\n\n"
            md_content += f"- **Status:** `{status_str}`\n"
            md_content += f"- **Requested Budget:** {budget} tokens\n"
            md_content += f"- **Effective Budget:** {res.effective_budget} tokens\n"
            md_content += f"- **Retained Tokens:** {ret_tok}\n"
            md_content += f"- **Overflow:** {res.overflow_tokens}\n"
            md_content += f"- **Original Tokens:** {orig_tok}\n\n"
            md_content += "## Optimized Context\n\n"
            md_content += res.serialized_markdown
            out_path.write_text(md_content, encoding="utf-8")
        else:
            out_path.write_text(res.serialized_markdown, encoding="utf-8")
        print(f"Optimization output successfully saved to: {out_path}")

    # Terminal summary
    print("\n" + "=" * 65)
    print("TOKEN OPTIMIZATION RESULTS")
    print("=" * 65)
    print(f"Status:            {status_str}")
    print(f"Compliance:        {'COMPLIANT' if res.is_compliant else 'OVERFLOW / NON-COMPLIANT'}")
    print(f"Requested Budget:  {budget} tokens")
    print(f"Effective Budget:  {res.effective_budget} tokens")
    print(f"Retained Tokens:   {ret_tok} tokens")
    print(f"Original Tokens:   {orig_tok} tokens")
    print(f"Token Savings:     {savings} tokens ({savings/max(1, orig_tok)*100:.1f}%)")
    print(f"Overflow:          {res.overflow_tokens} tokens")
    print(f"Selected Chunks:   {len(res.selected_chunks)}")
    print(f"Excluded Chunks:   {len(res.excluded_chunks)}")
    print(f"Runtime:           {duration_ms:.2f} ms")
    print("=" * 65)

    return 0 if res.is_compliant else 2


def cmd_test(args: argparse.Namespace) -> int:
    """Executes the test suite and displays clear execution metrics."""
    print_banner()
    print("Executing automated test suite...\n")

    from token_optimizer.app.routers.tests import resolve_distribution_paths, resolve_suite_targets

    try:
        pkg_root, tests_dir = resolve_distribution_paths()
    except FileNotFoundError as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1

    try:
        target_paths = resolve_suite_targets(tests_dir, args.suite or "all")
    except Exception as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1

    pytest_args = [sys.executable, "-m", "pytest"]
    for tp in target_paths:
        pytest_args.append(str(tp))

    pythonpaths = []
    if (pkg_root / "src").is_dir():
        pythonpaths.append(str(pkg_root / "src"))
    else:
        pythonpaths.append(str(pkg_root))

    pytest_args.extend(["-o", f"pythonpath={os.pathsep.join(pythonpaths)}"])
    if args.verbose:
        pytest_args.append("-v")

    sub_env = os.environ.copy()
    existing_pp = sub_env.get("PYTHONPATH", "")
    sub_env["PYTHONPATH"] = os.pathsep.join(pythonpaths + ([existing_pp] if existing_pp else []))

    t0 = time.perf_counter()
    p = subprocess.run(pytest_args, cwd=pkg_root, env=sub_env, capture_output=True, text=True)
    duration = time.perf_counter() - t0

    if p.stdout:
        sys.stdout.write(p.stdout)
    if p.stderr:
        sys.stderr.write(p.stderr)

    print(f"\nTest run completed in {duration:.2f} seconds with exit code {p.returncode}.")
    return p.returncode


def cmd_benchmark(args: argparse.Namespace) -> int:
    """Runs algorithmic benchmarks and prints throughput and optimality comparisons."""
    print_banner()
    print("Running Token Optimizer benchmarks...\n")

    budgets = [int(b.strip()) for b in args.budgets.split(",") if b.strip()]
    if not budgets:
        budgets = [500, 1000, 1500, 2000]

    from token_optimizer.algorithms.scoring_and_knapsack import (
        ScoredChunk,
        solve_exact_01_knapsack,
        solve_greedy_density_knapsack,
    )

    items = [
        ScoredChunk(f"item_{i}", f"content {i}", tokens=(i * 13) % 150 + 10, category="caller", is_protected=False, score=(i * 1.7) % 20 + 1.0)
        for i in range(150)
    ]

    results = []
    for b in budgets:
        t0 = time.perf_counter()
        dp_sel, dp_dropped, dp_score = solve_exact_01_knapsack(items, b)
        dp_ms = (time.perf_counter() - t0) * 1000
        dp_tok = sum(c.tokens for c in dp_sel)

        t1 = time.perf_counter()
        gr_sel, gr_dropped, gr_score = solve_greedy_density_knapsack(items, b)
        gr_ms = (time.perf_counter() - t1) * 1000
        gr_tok = sum(c.tokens for c in gr_sel)

        opt_ratio = (gr_score / dp_score) if dp_score > 0 else 1.0
        results.append({
            "budget": b,
            "dp_items": len(dp_sel),
            "dp_tokens": dp_tok,
            "dp_score": round(dp_score, 2),
            "dp_runtime_ms": round(dp_ms, 3),
            "greedy_items": len(gr_sel),
            "greedy_tokens": gr_tok,
            "greedy_score": round(gr_score, 2),
            "greedy_runtime_ms": round(gr_ms, 3),
            "optimality_ratio": round(opt_ratio, 4),
        })

    print(json.dumps(results, indent=2))
    if getattr(args, "output", None):
        Path(args.output).write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"Benchmark results saved to: {args.output}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    """Formats an optimization or benchmark result into markdown, HTML, or CSV."""
    in_path = Path(args.input)
    if not in_path.exists():
        print(f"Error: Report input file '{args.input}' not found.", file=sys.stderr)
        return 1

    raw = json.loads(in_path.read_text(encoding="utf-8"))
    fmt = args.format.lower()

    if fmt == "markdown":
        output = f"# Token Optimizer Experiment Report\n\n"
        output += f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}  \n"
        output += f"**Tool Version:** {__version__}  \n"
        output += f"**Platform:** {platform.platform()}  \n\n"
        output += "## Results Overview\n\n"
        output += "```json\n" + json.dumps(raw, indent=2) + "\n```\n"
    elif fmt == "html":
        output = f"<!DOCTYPE html><html><head><title>Token Optimizer Report</title>"
        output += "<style>body{font-family:sans-serif;margin:40px;background:#f8fafc;color:#1e293b}pre{background:#0f172a;color:#f8fafc;padding:16px;border-radius:8px}</style></head><body>"
        output += f"<h1>Token Optimizer Experiment Report</h1><p>Version {__version__}</p>"
        output += f"<pre>{json.dumps(raw, indent=2)}</pre></body></html>"
    elif fmt == "csv":
        output = "key,value\n"
        if isinstance(raw, dict):
            for k, v in raw.items():
                output += f'"{k}","{v}"\n'
        else:
            output += f'"data","{raw}"\n'
    else:
        output = json.dumps(raw, indent=2)

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"Report exported to: {args.output}")
    else:
        print(output)
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    """Launches the local developer testing web server."""
    print_banner()
    try:
        import uvicorn
        from token_optimizer.app.server import create_app
    except ImportError as e:
        print(f"Error: Web interface dependencies missing ({e}).", file=sys.stderr)
        print("Please install via: pip install -e .[app] or .[full]", file=sys.stderr)
        return 1

    host = args.host or "127.0.0.1"
    port = args.port or 8000
    print(f"Starting Token Optimizer Developer Testing Server on http://{host}:{port}")
    print("Press Ctrl+C to stop.\n")

    app = create_app()
    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


def main() -> None:
    """Main CLI entrypoint parser and dispatcher."""
    parser = argparse.ArgumentParser(
        prog="token-optimizer",
        description="Token Optimizer Developer Testing Edition — Deterministic 0-1 Knapsack Context Packing & AST Compression Engine",
    )
    parser.add_argument("-V", "--version", action="store_true", help="Show version information and exit.")

    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # doctor
    subparsers.add_parser("doctor", help="Run system diagnostics and check optional dependencies.")

    # optimize
    p_opt = subparsers.add_parser("optimize", help="Optimize code context within a token budget.")
    p_opt.add_argument("-i", "--input", required=True, help="Path to source file or directory.")
    p_opt.add_argument("-b", "--budget", type=int, default=1000, help="Token budget ceiling (default: 1000).")
    p_opt.add_argument("-c", "--config", default="CONFIG_C", help="Optimizer configuration (CONFIG_A..E, default: CONFIG_C).")
    p_opt.add_argument("-d", "--diff", default="", help="Patch diff for anchoring protected elements.")
    p_opt.add_argument("-l", "--language", default=None, help="Explicit language override.")
    p_opt.add_argument("-o", "--output", default=None, help="Output file path (.json, .md, .txt).")

    # test
    p_test = subparsers.add_parser("test", help="Execute built-in test suite.")
    p_test.add_argument("--suite", default="all", choices=["all", "unit", "integration", "budget", "compression", "parsers", "cli"], help="Test subset to run.")
    p_test.add_argument("-v", "--verbose", action="store_true", help="Verbose test runner output.")

    # benchmark
    p_bench = subparsers.add_parser("benchmark", help="Run algorithmic throughput and optimality benchmarks.")
    p_bench.add_argument("-d", "--dataset", default="", help="Optional dataset folder or fixture.")
    p_bench.add_argument("--budgets", default="500,1000,1500,2000", help="Comma-separated budget levels.")
    p_bench.add_argument("-o", "--output", default=None, help="Path to write JSON benchmark results.")

    # report
    p_rep = subparsers.add_parser("report", help="Format and export experiment results.")
    p_rep.add_argument("-i", "--input", required=True, help="Input result JSON file.")
    p_rep.add_argument("-f", "--format", default="markdown", choices=["markdown", "json", "html", "csv"], help="Export format.")
    p_rep.add_argument("-o", "--output", default=None, help="Output destination path.")

    # ui / serve
    p_ui = subparsers.add_parser("ui", help="Start the interactive developer testing web application.")
    p_ui.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1).")
    p_ui.add_argument("--port", type=int, default=8000, help="Port to bind (default: 8000).")
    p_ui.add_argument("--reload", action="store_true", help="Enable auto-reload for development.")

    args = parser.parse_args()

    if args.version:
        sys.exit(cmd_version(args))

    if not args.command:
        parser.print_help()
        sys.exit(0)

    cmd_map = {
        "doctor": cmd_doctor,
        "optimize": cmd_optimize,
        "test": cmd_test,
        "benchmark": cmd_benchmark,
        "report": cmd_report,
        "ui": cmd_ui,
    }

    handler = cmd_map.get(args.command)
    if handler:
        sys.exit(handler(args))
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
