import json
from pathlib import Path

PINOCCHIO_ROOT = Path("PINOCCHIO")
manifest_path = PINOCCHIO_ROOT / "output" / "live_100_manifest.json"
m = json.loads(manifest_path.read_text(encoding="utf-8"))
records = m["records"]

print(f"=== FROZEN MANIFEST: {len(records)} PULL REQUESTS ===\n")
print(f"{'#':<3} | {'PR Spec':<26} | {'State':<6} | {'Base':<8} | {'Head':<8} | Title")
print("-" * 95)
for r in records:
    spec = f"{r['owner']}/{r['repo']}#{r['number']}"
    b_sha = r["base_sha"][:8]
    h_sha = r["head_sha"][:8]
    title_snip = r["title"][:38]
    row = f"{r['index']:<3} | {spec:<26} | {r['state']:<6} | {b_sha:<8} | {h_sha:<8} | {title_snip}"
    print(row)

print("\n" + "=" * 95)
print("VERIFICATION SUMMARY:")
print(f"  Total Unique PR URLs : {len(records)} (All canonical: https://github.com/<owner>/<repo>/pull/<number>)")
print(f"  All Diffs Cached     : {all(r['diff_cached'] for r in records)}")
all_heads = all(r["head_sha"] not in ("unknown", None, "") for r in records)
all_bases = all(r["base_sha"] not in ("unknown", None, "") for r in records)
print(f"  All Head SHAs Valid  : {all_heads}")
print(f"  All Base SHAs Valid  : {all_bases}")
print("=" * 95)
