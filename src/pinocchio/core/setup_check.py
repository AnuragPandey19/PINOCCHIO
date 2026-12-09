"""Is this machine ready to verify a pull request? One list of checks, each with a fix.

Each check returns a ``Check``:

    Check(key="model", title="Jury model", status="fail",
          message="The model server at http://127.0.0.1:1234/v1 is not answering.",
          fix="Start LM Studio, load the model, and start its local server.")

``status`` is ``ok`` (ready), ``warn`` (works, but worse: for example approximate token
counts) or ``fail`` (verdicts cannot be produced until it is fixed). The settings page shows
the list; the dashboard shows a banner while anything is ``fail``.

Nothing here prints or returns a secret: the GitHub token and model key are only used, never
shown, and the ``.env`` file is checked for existence only.

The network calls (model server, GitHub) go through ``get``, so tests pass a fake one.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import asdict, dataclass
from typing import Any, Callable, Optional

GetFn = Callable[[str, dict[str, str], float], tuple[int, Any]]
"""get(url, headers, timeout) -> (HTTP status, parsed JSON or None). Raises on no connection."""

TIMEOUT_S = 4.0


@dataclass
class Check:
    key: str
    title: str
    status: str  # "ok" | "warn" | "fail"
    message: str
    fix: str = ""


def http_get(url: str, headers: dict[str, str], timeout: float) -> tuple[int, Any]:
    import httpx

    response = httpx.get(url, headers=headers, timeout=timeout)
    try:
        body = response.json()
    except ValueError:
        body = None
    return response.status_code, body


# ------------------------------------------------------------------ model
def check_model(get: GetFn = http_get) -> Check:
    from pinocchio.core.pipeline import build_jury_llm
    from pinocchio.jury.llm import custom

    title = "Jury model"
    _llm, status = build_jury_llm()
    if status.get("mode") != "llm":
        return Check("model", title, "fail",
                     "No model is configured, so every verdict will be ABSTAIN. "
                     f"({status.get('reason', 'no model')})",
                     "In .env set PINOCCHIO_LLM_BASE_URL (LM Studio: http://127.0.0.1:1234/v1) "
                     "and PINOCCHIO_LLM_MODEL, then restart the server.")
    model = status.get("model", "")
    if status.get("provider") != "custom":
        return Check("model", title, "ok",
                     f"{model} via {status.get('provider')} (a hosted service; it is not "
                     "contacted here, so a wrong key shows up on the first run).")
    base = custom.resolve_base_url()
    key = custom.resolve_api_key()
    headers = {} if key == custom.NO_KEY else {"Authorization": f"Bearer {key}"}
    try:
        code, body = get(f"{base}/models", headers, TIMEOUT_S)
    except Exception:
        return Check("model", title, "fail",
                     f"The model server at {base} is not answering.",
                     "Start LM Studio (or your server), load the model, and start the local server. "
                     "Then press Check again.")
    if code in (401, 403):
        return Check("model", title, "fail",
                     f"The model server at {base} refused the API key (HTTP {code}).",
                     "Fix PINOCCHIO_LLM_API_KEY in .env and restart the server.")
    if code in (502, 503, 504, 530):
        return Check("model", title, "fail",
                     f"{base} answered HTTP {code}: something (often a tunnel or proxy) is there, "
                     "but the model server behind it is not answering.",
                     "Start LM Studio's server on the machine the URL points to, then press Check again.")
    if code != 200:
        return Check("model", title, "fail",
                     f"The model server at {base} answered HTTP {code}.",
                     "Check PINOCCHIO_LLM_BASE_URL in .env; it should end in /v1.")
    ids = [m.get("id", "") for m in (body or {}).get("data", []) if isinstance(m, dict)]
    primary = custom.resolve_model(None)  # the first model asked for; fallbacks come later
    if ids and primary not in ids:
        shown = ", ".join(ids[:5]) + (" ..." if len(ids) > 5 else "")
        return Check("model", title, "fail",
                     f"The server is up but has no model named {primary!r}. It offers: {shown}.",
                     "Load that model in LM Studio, or set PINOCCHIO_LLM_MODEL in .env to one of "
                     "the names above (python scripts/check_llm.py --list shows them).")
    return Check("model", title, "ok", f"{primary} is available at {base}.")


# ------------------------------------------------------------------ GitHub
def check_github(get: GetFn = http_get) -> Check:
    from pinocchio.core.errors import GatewayError
    from pinocchio.web import auth

    title = "GitHub access"
    try:
        source = auth.resolve_token()
    except GatewayError as exc:
        return Check("github", title, "fail", f"The GitHub token setting is broken: {exc}",
                     "Fix GITHUB_TOKEN in .env and restart the server.")
    if source is None:
        return Check("github", title, "warn",
                     "No GitHub token: limited to 60 requests an hour, enough for about one "
                     "small pull request.",
                     "Create a read-only token at github.com/settings/tokens and put it in .env "
                     "as GITHUB_TOKEN.")
    try:
        code, body = get("https://api.github.com/rate_limit",
                         {"Authorization": f"Bearer {source.token}",
                          "Accept": "application/vnd.github+json"}, TIMEOUT_S)
    except Exception:
        return Check("github", title, "warn",
                     f"A token is set ({source.origin}) but GitHub could not be reached.",
                     "Check the internet connection, then press Check again.")
    if code == 401:
        return Check("github", title, "fail",
                     f"GitHub rejected the token from {source.origin}: it is wrong or expired.",
                     "Make a new token at github.com/settings/tokens and replace GITHUB_TOKEN in .env.")
    if code != 200:
        return Check("github", title, "warn", f"GitHub answered HTTP {code} to the token check.",
                     "Try again in a minute.")
    core = ((body or {}).get("resources") or {}).get("core") or {}
    left = core.get("remaining")
    extra = f" {left:,} of {core.get('limit', 0):,} requests left this hour." if isinstance(left, int) else ""
    return Check("github", title, "ok", f"Token from {source.origin} works.{extra}")


# ------------------------------------------------------------------ local pieces
def check_tokenizer() -> Check:
    from pinocchio.budget.tokenizer import tokenizer_status

    if tokenizer_status().get("exact"):
        return Check("tokenizer", "Token counting", "ok", "Exact counts (tiktoken cl100k_base).")
    return Check("tokenizer", "Token counting", "warn",
                 "The tokenizer vocabulary is missing, so token counts are estimates.",
                 "Run once with internet: python scripts/fetch_tokenizer.py")


def check_retrieval_models(cached: Optional[Callable[[str], bool]] = None) -> Check:
    from pinocchio.retrieve.hf_local import RETRIEVAL_MODELS, is_cached
    from pinocchio.retrieve.relevance import MODE_ENV, retrieval_mode

    title = "Code ranking models"
    try:
        mode = retrieval_mode()
    except ValueError as exc:
        return Check("retrieval", title, "fail", str(exc), f"Set {MODE_ENV} to full, bm25 or off.")
    if mode != "full":
        return Check("retrieval", title, "ok", f"Not needed: code is ranked by keywords ({MODE_ENV}={mode}).")
    is_here = cached or is_cached
    missing = [m for m in RETRIEVAL_MODELS if not is_here(m)]
    if missing:
        return Check("retrieval", title, "warn",
                     "Not downloaded yet: " + ", ".join(missing) + ". The first run downloads "
                     "them (about 150 MB) and needs internet.",
                     "Run one verification while online, or set PINOCCHIO_RETRIEVAL=bm25 in .env "
                     "to rank code by keywords only.")
    return Check("retrieval", title, "ok", "Both models are on this machine; no download needed.")


def check_github_sign_in() -> Check:
    """Optional: sign in with GitHub. Set up means both app settings; then the secret key is required."""
    from pinocchio.web import vault
    from pinocchio.web.routes import github_login

    title = "GitHub sign-in"
    s = github_login.settings()
    if not s["client_id"] and not s["client_secret"]:
        return Check("github_sign_in", title, "ok", "Not set up (optional): people sign in with a password.")
    if not (s["client_id"] and s["client_secret"]):
        return Check("github_sign_in", title, "fail", "Only one of the client ID and client secret is set.",
                     "Set both PINOCCHIO_GITHUB_CLIENT_ID and PINOCCHIO_GITHUB_CLIENT_SECRET in .env (from your GitHub App).")
    ok, message = vault.key_ready()
    if not ok:
        return Check("github_sign_in", title, "fail", message,
                     "Add PINOCCHIO_SECRET_KEY to .env; .env.example shows how to make one.")
    return Check("github_sign_in", title, "ok",
                 f"Set up. GitHub must send people back to {s['public_url']}{github_login.CALLBACK_PATH}.")


def check_data_dir() -> Check:
    from pinocchio.core.paths import data_dir

    folder = data_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".write-test-", delete=True):
            pass
    except OSError as exc:
        return Check("data", "Data folder", "fail", f"Cannot write to {folder}: {exc}",
                     "Make the folder writable, or point PINOCCHIO_DATA_DIR in .env elsewhere.")
    return Check("data", "Data folder", "ok", f"{folder} is writable.")


def check_env_file() -> Check:
    from pinocchio.core.paths import PROJECT_ROOT

    if os.environ.get("PINOCCHIO_NO_DOTENV") == "1":
        return Check("env", "Settings file", "ok", "Not read in this mode (PINOCCHIO_NO_DOTENV=1).")
    if (PROJECT_ROOT / ".env").is_file():
        return Check("env", "Settings file", "ok", ".env found.")
    return Check("env", "Settings file", "warn",
                 "There is no .env file, so only settings from the environment are used.",
                 "Copy .env.example to .env and fill in the values.")


def run_checks(get: GetFn = http_get) -> dict[str, Any]:
    """All checks, in the order a new user should fix them."""
    from pinocchio.core.pipeline import _load_env_file

    _load_env_file()
    checks = [check_env_file(), check_model(get), check_github(get), check_github_sign_in(), check_tokenizer(),
              check_retrieval_models(), check_data_dir()]
    return {"ready": all(c.status != "fail" for c in checks), "checks": [asdict(c) for c in checks]}
