#!/usr/bin/env python3
"""Compare targeted fmt results without conflating fixes and regressions."""
import json
from pathlib import Path

before = json.loads(Path("fmt-baseline.json").read_text())
after = json.loads(Path("fmt-candidate.json").read_text())
assert before["cases"] == after["cases"]

def key(row):
    return row["input"], tuple(row["args"])

b = {key(r): r for r in before["differences"]}
a = {key(r): r for r in after["differences"]}
assert len(b) == len(before["differences"])
assert len(a) == len(after["differences"])
report = {
    "cases": before["cases"],
    "before_matches": before["matches"],
    "after_matches": after["matches"],
    "fixed": [b[k] for k in sorted(b.keys() - a.keys())],
    "regressed": [a[k] for k in sorted(a.keys() - b.keys())],
    "changed_mismatches": [
        {"before": b[k], "after": a[k]}
        for k in sorted(b.keys() & a.keys()) if b[k] != a[k]
    ],
}
Path("fmt-experiment.json").write_text(json.dumps(report, indent=2) + "\n")
print({k: len(v) if isinstance(v, list) else v for k,v in report.items()})
