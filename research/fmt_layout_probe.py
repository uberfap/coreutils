#!/usr/bin/env python3
"""Separate plain-text wrapping behavior from tab and paragraph handling."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys

gnu, candidate = sys.argv[1:]
env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
fixtures = [
    "one two three four five",
    "The quick brown fox jumps over the lazy dog.",
    "aa bb cc dd ee",
    "a b c d e f g h",
    "alpha beta gamma delta epsilon",
    "a much longer word followed by tiny words",
    "one.  Two three.  Four five six.",
    "one two\nthree four five",
    "    one two three four five",
    "one\ttwo three four five",
    "one two three four five\n\nsix seven",
]
options = [[], *[["-w", str(n)] for n in (7, 8, 10, 12, 15, 16, 18, 19, 20, 21, 24, 30)]]
options += [["-w", str(w), "-g", str(g)] for w, g in itertools.product((12, 20, 30), (5, 8, 10, 11)) if g < w]
options += [["-g", str(g)] for g in (5, 7, 10, 15, 20)]
options += [["-q", "-w", str(w)] for w in (10, 20)]
# -q is a uutils extension and is deliberately excluded from GNU parity.
options = [a for a in options if "-q" not in a]

def run(cmd, data):
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=3, env=env)
    return p.returncode, p.stdout, p.stderr

rows = []
matches = 0
for text, argv in itertools.product(fixtures, options):
    data = (text + "\n").encode()
    a = run([gnu, *argv], data)
    b = run([candidate, "fmt", *argv], data)
    if a == b:
        matches += 1
        continue
    rows.append({
        "input": text, "args": argv,
        "gnu": {"code": a[0], "stdout": a[1].decode(), "stderr": a[2].decode()},
        "uutils": {"code": b[0], "stdout": b[1].decode(), "stderr": b[2].decode()},
        "same_words": a[1].split() == b[1].split(),
    })
report = {"cases": len(fixtures) * len(options), "matches": matches, "differences": rows}
Path("fmt-layout-probe.json").write_text(json.dumps(report, indent=2) + "\n")
print("fmt layout:", report["cases"], "cases,", matches, "matches,", len(rows), "differences")
print("Plain original example:")
for row in rows:
    if row["input"] == fixtures[0] and row["args"] in (["-w", "20"], ["-w", "20", "-g", "10"]):
        print(json.dumps(row))
