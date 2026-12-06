import collections
import os
import zipfile
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
default_zip = str(repo_root.parent / "Multi_Benchmarks.zip")
zip_path = Path(os.environ.get("PINOCCHIO_BENCHMARK_ZIP", default_zip))
with zipfile.ZipFile(zip_path, "r") as z:
    counts = collections.defaultdict(lambda: {"correct": 0, "overfitting": 0})
    for n in z.namelist():
        if n.endswith("/") or n.startswith("__") or ".DS_Store" in n:
            continue
        parts = n.split("/")
        # Path structure: Multi_Benchmarks/{label}/{benchmark}/...
        if len(parts) >= 3:
            label = parts[1]
            benchmark = parts[2]
            fname = parts[-1]

            # Check if there is an intermediate project directory
            # e.g., Multi_Benchmarks/correct/Defects4j/Closure/patch_...
            # parts = ["Multi_Benchmarks", "correct", "Defects4j", "Closure", "patch_1.patch"]
            fname_lower = fname.lower()
            if len(parts) == 5:
                project = parts[3]
            elif fname_lower.startswith("patch_"):
                # e.g. patch_Bugs.jar_Commons-Math_...
                # or Patch_JacksonDatabind_302_1.patch
                body = fname[len("patch_") :]
                tokens = body.split("_")
                if tokens[0].lower() in ("bugs.jar", "bugsjar", "bears", "defects4j", "quixbugs"):
                    project = tokens[1] if len(tokens) > 1 else tokens[0]
                else:
                    project = tokens[0]
            elif len(parts) == 4 and not parts[3].endswith(".patch"):
                project = parts[3]
            else:
                project = "misc"

            # Clean project name
            project = project.replace(".patch", "").strip().lower()
            counts[(benchmark, project)][label] += 1

print(f"{'Benchmark':<15} {'Project':<22} {'Total':>6} {'Correct':>8} {'Overfitting':>12}")
print("-" * 65)
total_patches = 0
items_sorted = sorted(
    counts.items(),
    key=lambda x: x[1]["correct"] + x[1]["overfitting"],
    reverse=True,
)
for (benchmark, project), c in items_sorted:
    tot = c["correct"] + c["overfitting"]
    total_patches += tot
    print(f"{benchmark:<15} {project:<22} {tot:>6} {c['correct']:>8} {c['overfitting']:>12}")
print("-" * 65)
print(f"Total Patches: {total_patches}")
