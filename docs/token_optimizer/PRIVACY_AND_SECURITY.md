# Privacy, Security & Sanitization Specification

## 1. Absolute Privacy Guarantees

The Token Optimizer Developer Testing Edition is designed for safe, zero-leak distribution to colleagues, external researchers, and friends.

### Zero Secrets & Zero Credentials
- **No API Keys:** The package requires zero API keys (no OpenAI, Anthropic, OpenRouter, Hugging Face, or GitHub tokens).
- **No Telemetry:** Zero analytics, pingbacks, usage tracking, or outbound network calls.
- **Pure Local Execution:** All parsing, scoring, knapsack solving, compression, and UI rendering execute 100% locally on your machine.
- **Safe by Default:** Source code uploaded to the playground is never transmitted to any third party.

---

## 2. Ingestion Defense & Sandbox Security

The developer testing interface includes strict defenses against malicious code and malformed archives:

1. **Never Executes Uploaded Code:**
   - Ingested files are evaluated strictly through static syntax tree parsing (`ast.parse`) and grammar inspection.
   - Code is never executed, evaluated, imported, or executed in a runtime process.

2. **ZIP Decompression Defenses:**
   - **Path Traversal Protection:** Every archive entry is sanitized against path traversal (`..` or leading `/`), rejecting attempts to overwrite files outside the target directory.
   - **Symlink / Hardlink Neutralization:** Symlinks and hardlinks in archives are explicitly ignored to prevent host filesystem probing.
   - **Decompression Bomb Protection:** Archives are limited to 50MB compressed, 150MB uncompressed, and a maximum of 500 files.

3. **Input Sanitization:**
   - Binary files and invalid UTF-8 sequences are decoded safely with Unicode replacement characters without raising uncaught exceptions.

---

## 3. Exclusion Manifest for Distribution

The following files and patterns are strictly excluded from the distributable archive:

- `.env`, `.env.local`, `.env.*`
- Private keys, certificates (`*.pem`, `*.key`)
- Virtual environments (`.venv`, `venv`, `env`)
- Python bytecode and caches (`__pycache__`, `.pytest_cache`, `*.pyc`)
- Node modules (`node_modules`)
- Sealed oracle manifests and private benchmark datasets
- Machine-specific paths and user credential caches
