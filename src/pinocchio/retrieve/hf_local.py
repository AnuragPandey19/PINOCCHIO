"""Load Hugging Face models from the local cache first, and only go online if they are missing.

Before v4 every verify asked huggingface.co whether the embedding and reranker models had
changed, even when both were already on disk. That made each run depend on the internet and
added a few seconds. Now:

    load_local_first(SentenceTransformer, "BAAI/bge-small-en-v1.5", device="cpu")

tries ``local_files_only=True`` first. If the model is not cached (or this version of
sentence-transformers does not accept the argument), it loads the normal way, which downloads
the model once.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)

RETRIEVAL_MODELS = ("BAAI/bge-small-en-v1.5", "cross-encoder/ms-marco-MiniLM-L-6-v2")
"""The two models "full" retrieval uses: embeddings, then the cross-encoder."""


def load_local_first(factory: Callable[..., Any], name: str, **kwargs: Any) -> Any:
    try:
        return factory(name, local_files_only=True, **kwargs)
    except Exception as exc:  # not cached, or an older library without the argument
        logger.info("%s not loaded from the local cache (%s); loading online.", name, exc)
    return factory(name, **kwargs)


def is_cached(name: str) -> bool:
    """True if the model's config file is in the Hugging Face cache on this machine."""
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return False
    try:
        found = try_to_load_from_cache(repo_id=name, filename="config.json")
    except Exception:
        return False
    return isinstance(found, str)
