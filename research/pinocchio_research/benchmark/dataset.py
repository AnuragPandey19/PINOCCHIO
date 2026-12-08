"""Labelled patches from Multi_Benchmarks.zip -> a fair, reproducible sample.

Owner: Anurag (`benchmark/`).

Fair means two things (both measured, see `normalise.py`):

1. Every patch is normalised, so formatting cannot reveal the label.
2. The sample is SIZE-MATCHED: correct and overfitting patches are drawn in equal
   numbers from the same (benchmark, lines-added band, lines-removed band) cell.
   In this dataset most correct patches are developer fixes and most overfitting
   ones are tool-generated, so patch size alone predicts the label ~81% of the
   time. Inside a matched sample size predicts nothing, so a model that scores
   well must be judging the code. The price: cells with only one class are
   skipped, so the sample is not the dataset's natural mix - stated in results.

The sample (ids, labels, cells, seed) is written to a manifest before any model
call, so the exact patches can be re-run and checked.
"""

from __future__ import annotations

import hashlib
import json
import random
import zipfile
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from pinocchio_research.benchmark.normalise import normalise_patch, reverse_patch, structure_counts


@dataclass(frozen=True)
class LabelledPatch:
    patch_id: str
    """Path inside the zip, e.g. Multi_Benchmarks/correct/Defects4j/patch_Chart_11_1.patch"""
    label: str  # "correct" | "overfitting"
    benchmark: str
    text: str
    """Normalised patch text - the only thing the model sees."""
    sha256: str
    cell: str
    origin: str = "apr"
    """"developer" (human fix from the benchmark) or "apr" (made by a repair tool).
    In this dataset every overfitting patch is "apr" while most correct ones are
    "developer" - so "correct vs overfitting" partly equals "human vs tool". The
    apr-only sample removes that confound."""
    reversed_fix: bool = False
    """True when the stored diff was fixed->buggy and was flipped back (Defects4J)."""


def _band(n: int) -> str:
    return "0" if n == 0 else "1" if n == 1 else "2-3" if n <= 3 else "4-7" if n <= 7 else "8-15" if n <= 15 else "16+"


def load_patches(zip_path: Path) -> tuple[list[LabelledPatch], dict[str, int]]:
    patches: list[LabelledPatch] = []
    skipped = {"mac_metadata": 0, "empty_after_normalising": 0}
    with zipfile.ZipFile(zip_path) as z:
        for name in sorted(z.namelist()):
            if not name.endswith(".patch"):
                continue
            if name.startswith("__MACOSX") or PurePosixPath(name).name.startswith("._"):
                skipped["mac_metadata"] += 1
                continue
            parts = name.split("/")
            label, benchmark = parts[1], parts[2]
            if label not in ("correct", "overfitting"):
                continue
            raw = z.read(name).decode("utf-8", errors="ignore")
            # Decided from the FILE FORMAT, never from the label: in this archive only the
            # benchmarks' own developer patches carry git headers ("diff --git", or
            # "--- a/" for Bears); every repair-tool patch uses tool-specific headers.
            is_git = raw.startswith("diff --git")
            developer = is_git or (benchmark == "Bears" and raw.lstrip().startswith("--- a/"))
            flip = benchmark == "Defects4j" and is_git
            text = normalise_patch(reverse_patch(raw) if flip else raw)
            if not text.strip():
                skipped["empty_after_normalising"] += 1
                continue
            added, removed, _ctx, _parts = structure_counts(text)
            patches.append(
                LabelledPatch(
                    patch_id=name,
                    label=label,
                    benchmark=benchmark,
                    text=text,
                    sha256=hashlib.sha256(text.encode()).hexdigest(),
                    cell=f"{benchmark}|+{_band(added)}|-{_band(removed)}",
                    origin="developer" if developer else "apr",
                    reversed_fix=flip,
                )
            )
    return patches, skipped


def matched_sample(
    patches: list[LabelledPatch], n_pairs: int, seed: int = 42, exclude: set[str] | None = None
) -> list[LabelledPatch]:
    """n_pairs correct + n_pairs overfitting, matched cell by cell, in a fixed random order.

    `exclude`: patch ids that must not be drawn (used to keep the DEV sample disjoint
    from the TEST sample - prompts are tuned on dev, never on test).
    """
    if exclude:
        patches = [p for p in patches if p.patch_id not in exclude]
    rng = random.Random(seed)
    cells: dict[str, dict[str, list[LabelledPatch]]] = defaultdict(lambda: {"correct": [], "overfitting": []})
    for p in patches:
        cells[p.cell][p.label].append(p)
    pairs: list[tuple[LabelledPatch, LabelledPatch]] = []
    for key in sorted(cells):
        c, o = cells[key]["correct"][:], cells[key]["overfitting"][:]
        rng.shuffle(c)
        rng.shuffle(o)
        pairs.extend(zip(c, o))
    rng.shuffle(pairs)
    if n_pairs > len(pairs):
        raise ValueError(f"only {len(pairs)} matched pairs exist; asked for {n_pairs}")
    chosen = [p for pair in pairs[:n_pairs] for p in pair]
    rng.shuffle(chosen)
    return chosen


def write_manifest(sample: list[LabelledPatch], path: Path, *, seed: int, source: Path, skipped: dict[str, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "source": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "seed": seed,
        "design": "size-matched pairs within (benchmark, added band, removed band); normalised text; "
                  "Defects4J developer diffs flipped to buggy->fixed",
        "skipped_when_loading": skipped,
        "patches": [{k: v for k, v in asdict(p).items() if k != "text"} for p in sample],
    }
    path.write_text(json.dumps(body, indent=1), encoding="utf-8")
