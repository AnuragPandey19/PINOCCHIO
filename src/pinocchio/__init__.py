"""PINOCCHIO — budget-aware verification of AI-generated code patches.

An overfitted patch is a patch that lies: it passes every test it was given while
leaving the real defect in place. PINOCCHIO catches the lie, under a hard token
budget, and reports exactly what the verdict cost.

See `docs/PRD.md` for what this is, `docs/Architecture.md` for how it is built, and
`docs/Rules.md` before writing any code.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
