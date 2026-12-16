#!/usr/bin/env python3
"""Deterministic black-box comparison of numeric and text utilities."""
import argparse
import base64
import collections
import itertools
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

UTILITIES = ("sort", "join", "nl", "fmt", "numfmt", "seq", "base64", "base32")
ENV = {**os.environ, "LC_ALL": "C", "LANG": "C"}
for key in ("POSIXLY_CORRECT", "LANGUAGE"):
    ENV.pop(key, None)

def run(command, data, cwd):
    try:
        p = subprocess.run(command, input=data, capture_output=True, cwd=cwd,
                           env=ENV, timeout=3)
        return dict(code=p.returncode, stdout=base64.b64encode(p.stdout).decode(),
                    stderr=base64.b64encode(p.stderr).decode())
    except subprocess.TimeoutExpired:
        return {"timeout": True}

def cases():
    rng = random.Random(17590)
    texts = [b"", b"\n", b"a", b"b\na\n", b"a\n\nb", b"01\n1\n-1\n",
             b"2.0\n2\n-0\n0\n", b"1e3\n1000\nNaN\ninf\n",
             b"a:2\nb:1\na:3\n", b"a\0b\nc", b"\xff\nb\n",
             "é\nA\nß\n".encode(), b"one two three four five\n\nsix seven\n"]
    for _ in range(40):
        texts.append(b"\n".join(bytes(rng.choice(b"abAB0123 -.:,\t") for _ in range(rng.randrange(0, 20)))
                                for _ in range(rng.randrange(1, 10))))
    for data, opts in itertools.product(texts, [[], ["-r"], ["-u"], ["-f"], ["-b"],
                                               ["-n"], ["-g"], ["-h"], ["-V"],
                                               ["-s", "-t:", "-k2,2n"], ["-z"]]):
        yield "sort", opts, data, {}
    for data, opts in itertools.product(texts, [[], ["-ba"], ["-bt"], ["-bn"],
                                               ["-ba", "-v-2", "-i3", "-w3"],
                                               ["-ba", "-nrz", "-w2"], ["-ba", "-s:"]]):
        yield "nl", opts, data, {}
    for data, opts in itertools.product(texts, [[], ["-w10"], ["-w20"], ["-s", "-w15"],
                                               ["-u", "-w20"], ["-c", "-w20"]]):
        yield "fmt", opts, data, {}
    numbers = [b"", b"0\n", b"-0\n", b"1\n", b"-1\n", b"+42\n", b"999\n1000\n1001\n",
               b"1023\n1024\n1025\n", b"999999999999999999999\n",
               b"1.25\n-1.25\n", b"1K\n2M\n", b"1Ki\n2Mi\n",
               b" 123 \n", b"bad\n", b"1e3\n", b"12 34\n"]
    for data, opts in itertools.product(numbers, [[], ["--to=si"], ["--to=iec"],
            ["--to=iec-i"], ["--from=auto"], ["--from=si", "--to=iec"],
            ["--invalid=ignore"], ["--padding=8"], ["--round=nearest", "--to=si"],
            ["--field=2", "--invalid=ignore"]]):
        yield "numfmt", opts, data, {}
    sequences = [["0"], ["1"], ["-2", "2"], ["1", "3"], ["3", "-1", "1"],
                 ["1", "-1", "3"], ["0", ".1", ".3"], ["-1", ".25", "0"],
                 ["1.00", "0.10", "1.30"], ["1e-2", "1e-2", "5e-2"],
                 ["-0.0", "0.1", "0.3"], ["999", "1", "1001"], ["1", "0", "2"],
                 ["1", "bad"], ["2", "1"]]
    for args, opts in itertools.product(sequences, [[], ["-w"], ["-s", ","],
                                                      ["-f", "%.2f"]]):
        yield "seq", [*opts, "--", *args], b"", {}
    pairs = [(b"a 1\nb 2\n", b"a x\nb y\n"), (b"a 1\na 2\n", b"a x\na y\n"),
             (b"a:1\nb:2\n", b"a:x\nc:z\n"), (b"", b"a 1\n"),
             (b"a\nb\n", b"a\nc\n"), (b"a\0b\0", b"a\0c\0")]
    for (a, b), opts in itertools.product(pairs, [[], ["-a1"], ["-a2"], ["-v1"],
            ["-t:"], ["-o", "0,1.2,2.2"], ["-e", "NA", "-a1", "-o", "auto"], ["-z"]]):
        yield "join", [*opts, "left", "right"], b"", {"left": a, "right": b}
    raw = [b"", b"a", b"ab", b"abc", b"\0\xff\n", bytes(range(256))]
    raw.extend(rng.randbytes(n) for n in (1, 2, 3, 5, 57, 58, 76, 77, 100, 1024))
    for util, encoder in [("base64", base64.b64encode), ("base32", base64.b32encode)]:
        for data, opts in itertools.product(raw, [[], ["-w0"], ["-w1"], ["-w7"]]):
            yield util, opts, data, {}
        for data in raw:
            enc = encoder(data)
            for encoded in [enc, enc.rstrip(b"="), enc + b"!", enc[:3] + b"\n" + enc[3:]]:
                for opts in [["-d"], ["-di"]]:
                    yield util, opts, encoded, {}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--control", action="store_true")
    args = parser.parse_args()
    candidate = str(args.candidate.resolve(strict=True))
    refs = {u: shutil.which(u) for u in UTILITIES}
    for util, path in refs.items():
        assert path, util
        version = subprocess.check_output([path, "--version"], env=ENV)
        assert b"GNU coreutils) 9.12" in version, (util, version)
    totals = collections.Counter()
    by_util = collections.defaultdict(collections.Counter)
    discrepancies = []
    with tempfile.TemporaryDirectory(prefix="numeric-diff-") as cwd:
        for index, (util, opts, data, files) in enumerate(cases()):
            for name, value in files.items():
                (Path(cwd) / name).write_bytes(value)
            ref = run([refs[util], *opts], data, cwd)
            actual = run([candidate, util, *opts], data, cwd)
            if ref == actual and "timeout" not in ref:
                key = "exact"
            elif (ref.get("code") not in (0, None) and ref.get("code") == actual.get("code")
                  and ref.get("stdout") == actual.get("stdout")):
                key = "diagnostic_only"
            else:
                key = "behavioral_difference"
            totals[key] += 1
            by_util[util][key] += 1
            if key != "exact":
                discrepancies.append(dict(index=index, utility=util, args=opts,
                    stdin_base64=base64.b64encode(data).decode(),
                    files_base64={k: base64.b64encode(v).decode() for k,v in files.items()},
                    reference=ref, candidate=actual, classification=key))
    report = dict(cases=sum(totals.values()), totals=dict(totals),
                  by_utility={k: dict(v) for k,v in by_util.items()}, differences=discrepancies)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k:v for k,v in report.items() if k != "differences"}, indent=2))
    if args.control and discrepancies:
        raise SystemExit("GNU self-comparison failed")

if __name__ == "__main__":
    main()
