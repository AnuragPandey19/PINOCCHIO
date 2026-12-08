"""Check that PINOCCHIO can reach your model server - one short request.

    python scripts/check_llm.py            # sends one tiny prompt, prints model + tokens
    python scripts/check_llm.py --list     # lists the model names your server offers

Reads PINOCCHIO/.env. Prints the settings it uses, never the key itself.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pinocchio.core.pipeline import _load_env_file  # noqa: E402
from pinocchio.core.errors import LLMError  # noqa: E402
from pinocchio.jury.llm import custom  # noqa: E402
from pinocchio.jury.llm.factory import build_model, resolve_provider  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true", help="list the models your server offers")
    args = parser.parse_args()
    _load_env_file()
    try:
        provider = resolve_provider()
        if provider is None:
            print("No model configured. Set PINOCCHIO_LLM_BASE_URL and PINOCCHIO_LLM_MODEL in PINOCCHIO/.env")
            return 1
        print(f"provider : {provider}")
        if provider == "custom":
            print(f"base URL : {custom.resolve_base_url()}")
            print(f"key set  : {custom.resolve_api_key() != custom.NO_KEY}")
        if args.list and provider == "custom":
            lister = custom.CustomClient(
                custom.resolve_api_key(), base_url=custom.resolve_base_url(), model="(listing)"
            )
            for item in lister.list_models():
                print("  -", item.get("id"))
            return 0
        model = build_model(provider)
        assert model is not None
        print(f"model    : {model.name}")
        reply = model.generate_json(
            "Answer with JSON only.", 'Reply with {"ok": true, "word": "pinocchio"}.', {"type": "object"}
        )
    except LLMError as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}")
        return 2
    print(f"answer   : {reply.data}")
    print(f"answered by {reply.model} in {reply.seconds}s; tokens {reply.tokens or 'not reported by server'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
