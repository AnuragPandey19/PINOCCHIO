# Project Structure

```text
PINOCCHIO_v2_4_FINAL_RELEASE/
├── README.md                          # Project overview, capabilities, quick start, index
├── QUICK_START.md                     # Minimal extract-setup-run instructions
├── INSTALLATION_GUIDE.md              # Windows/Unix automated and manual installation
├── SYSTEM_REQUIREMENTS.md             # Python, OS, RAM, disk, and port requirements
├── CONFIGURATION_GUIDE.md             # Offline/online matrix, env vars, ports, DB init
├── USER_GUIDE.md                      # Web UI walkthrough and budget/verdict interpretation
├── DEVELOPER_GUIDE.md                 # Cross-package layout, frontend dev, key entrypoints
├── ARCHITECTURE.md                    # Complete architecture + 9 Mermaid diagrams
├── PROJECT_STRUCTURE.md               # This folder-by-folder guide
├── API_REFERENCE.md                   # Exact FastAPI endpoints and schemas
├── DATABASE_DOCUMENTATION.md          # SQLite WAL schema, relationships, backup/reset
├── TESTING_AND_VALIDATION.md          # Test suites, commands, reported & clean-room results
├── BENCHMARK_METHODOLOGY.md           # Tokenizer, measurement boundaries, timing, limits
├── KNOWN_LIMITATIONS.md               # Single-bundle constraint, syntax vs semantics, etc.
├── TROUBLESHOOTING.md                 # Common setup, port, parser, and DB fixes
├── SECURITY.md                        # Secrets policy, path traversal protection, audit
├── CHANGELOG.md                       # Release changelog
├── LICENSE                            # Dual notice: PINOCCHIO (MIT) & TokenOptimizer (Unresolved)
├── RELEASE_AUDIT.md                   # Clean-room extraction, runtime, & test audit report
├── RELEASE_MANIFEST.json              # File inventory with sizes and SHA-256 hashes
├── SHA256SUMS.txt                     # Standard SHA-256 checksums for all release files
├── requirements-runtime.txt           # Pinned runtime, API, Tree-Sitter, ML, pytest deps
├── config/
│   └── .env.example                   # Safe template with placeholder optional API keys
├── docs/
│   ├── architecture/
│   │   └── pipeline_lifecycle.md      # Detailed Stage 1–8 execution trace
│   ├── modules/                       # Subsystem implementation documentation
│   └── research/T8/manifests/         # Required at runtime/test time: anchored by PilotManifestLoader SHA-256 verification for Evaluation Lab (/api/evaluation/cohort) and T8 integrity/security tests
├── examples/
│   ├── example_workflow.md            # Reproducible CLI and API walkthrough
│   ├── run_benchmark_and_demos.py     # Portable benchmark & 3 live demo script
│   ├── sample_input/                  # billing.py, patch.diff
│   └── sample_output/                 # Pre-recorded demo_outputs.json & benchmark_results.csv
├── frontend/                          # React 19 + TypeScript + Vite 8 UI
│   ├── dist/                          # Prebuilt static assets served by FastAPI
│   ├── src/                           # UI source (views, components, api client)
│   ├── package.json
│   └── package-lock.json
├── PINOCCHIO/                         # Main assessment platform
│   ├── src/pinocchio/                 # API, storage, jury, calibration, decision, retrieval
│   ├── tests/                         # Unit, integration, security, and E2E tests
│   ├── scripts/                       # Research/project utility scripts
│   ├── output/                        # Curated research artifacts: controlled_evidence_jury_evaluation.{json,md}, final_research_package/, frozen_benchmark_{manifest,metrics,report}, frozen_isotonic_calibrator.pkl, repository_disjoint_{manifest,metrics,report}
│   ├── data/.gitkeep                  # Runtime SQLite directory (initialized clean)
│   ├── pyproject.toml
│   └── requirements.txt
├── TokenOptimizer_Developer_Edition/  # Standalone Knapsack & Compression Engine
│   ├── src/token_optimizer/           # Algorithms, adapters, integration, tokenizer
│   ├── tests/                         # Phase 2 & Phase 3 unit/regression/stress suites
│   ├── pyproject.toml
│   └── requirements.txt
├── scripts/                           # Portable setup, backend, test, and demo scripts
│   ├── setup_windows.ps1 / setup_unix.sh
│   ├── run_backend.ps1   / run_backend.sh
│   ├── run_tests.ps1     / run_tests.sh
│   └── run_demo.ps1      / run_demo.sh
└── ../../archive/v2_4_release/test_results/                      # Verified JUnit XMLs, JSON summary, benchmark CSV
```
