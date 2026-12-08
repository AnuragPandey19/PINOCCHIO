"""Language-model access. Owner: Anurag.

Several providers behind one small interface (`JSONModel`), so the jury never knows
which provider answered - and so tests can use a fake:

    custom.py        your own server: any OpenAI-style API at a base URL (v3)
    gemini.py        Google Gemini
    nvidia.py        NVIDIA-hosted open models (OpenAI-style chat API)
    base.py          the shared answer type, interface and fallback logic
    factory.py       picks the provider from PINOCCHIO_LLM_PROVIDER / the keys set (v3)
    jury_adapter.py  plugs a model into the evidence jury and logs every call (v3)
"""

from pinocchio.jury.llm.base import JSONModel, LLMResponse
from pinocchio.jury.llm.custom import CustomClient
from pinocchio.jury.llm.factory import build_model, resolve_provider
from pinocchio.jury.llm.gemini import GeminiClient
from pinocchio.jury.llm.jury_adapter import JuryLLM
from pinocchio.jury.llm.nvidia import NvidiaClient

__all__ = [
    "CustomClient",
    "GeminiClient",
    "JSONModel",
    "JuryLLM",
    "LLMResponse",
    "NvidiaClient",
    "build_model",
    "resolve_provider",
]
