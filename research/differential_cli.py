#!/usr/bin/env python3
"""Fork-only, deterministic black-box comparison of small text utilities."""
import argparse
import base64
import itertools
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

UTILITIES = ("cut", "uniq", "paste", "comm", "tr", "fold", "head", "tail", "expand", "unexpand")
ENV = {**os.environ, "LC_ALL": "C", "LANG": "C"}
ENV.pop("POSIXLY_CORRECT", None)
ENV.pop("LANGUAGE", None)


def encode(data):
    return base64.b64encode(data).decode("ascii")


def run(argv, data, cwd):
    try:
        p = subprocess.run(argv, input=data, capture_output=True, cwd=cwd,
                           env=ENV, timeout=3, check=False)
        return {"code": p.returncode, "stdout": encode(p.stdout),
                "stderr": encode(p.stderr)}
    except subprocess.TimeoutExpired:
        return {"timeout": True}


def cases():
    rng = random.Random(17481)
    inputs = [b"", b"\n", b"a", b"a\n", b"a\n\n", b"a:b::c\n:d:\n",
              b"a\tb\tc\n\nx\ty", b"a\0b\nc\0", b"\xff:a\n",
              b"a\na\nb\nb\n", "aé:β\n".encode()]
    for _ in range(64):
        inputs.append(bytes(rng.choice(b"ab :\t\n\x00\xff") for _ in range(rng.randrange(1, 45))))
    for data, args in itertools.product(inputs, [
        ["-b", "1,3-4"], ["-b", "2-"], ["-b", "-2,2-3"],
        ["-f", "1,3", "-d", ":"], ["-f", "2-", "-d", ":"],
        ["-s", "-f", "1", "-d", ":"], ["-z", "-b", "1-2"],
        ["-f", "1,2", "--output-delimiter=|"],
    ]):
        yield "cut", args, data, {}
    for data, args in itertools.product(inputs, [
        [], ["-c"], ["-d"], ["-u"], ["-i"], ["-f", "1"],
        ["-s", "1"], ["-w", "1"], ["-z"], ["-c", "-i"],
    ]):
        yield "uniq", args, data, {}
    for data, args in itertools.product(inputs, [
        ["a-z", "A-Z"], ["-d", "[:digit:]"], ["-s", "ab"],
        ["-ds", "a", "b"], ["-c", "-d", "ab"], ["-t", "abc", "x"],
        ["-s", "[:space:]"], [r"\t", ":"], [r"\000", "x"],
    ]):
        yield "tr", args, data, {}
    for util, choices in [
        ("fold", [["-w", "1"], ["-w", "4"], ["-s", "-w", "4"], ["-b", "-w", "7"]]),
        ("head", [["-n", "0"], ["-n", "2"], ["-n", "-1"], ["-c", "4"], ["-c", "-3"], ["-z", "-n", "2"]]),
        ("tail", [["-n", "0"], ["-n", "2"], ["-n", "+2"], ["-c", "4"], ["-c", "+3"], ["-z", "-n", "2"]]),
        ("expand", [[], ["-i"], ["-t", "3"], ["-t", "2,5,9"]]),
        ("unexpand", [[], ["-a"], ["-t", "3"], ["-t", "2,5,9"]]),
    ]:
        for data, args in itertools.product(inputs, choices):
            yield util, args, data, {}
    file_pairs = [
        (b"", b""), (b"a\nb\n", b"x\n"), (b"a\n\nb", b"\n"),
        (b"\x00a\n", b"\xff\n"), (b"a\nb\nc\n", b"a\nc\nd\n"),
        (b"a\0b\0", b"a\0c\0"),
    ]
    for left, right in file_pairs:
        files = {"left": left, "right": right}
        for options in [[], ["-s"], ["-d", ":|"], ["-d", r"\0"], ["-z"]]:
            yield "paste", [*options, "left", "right"], b"", files
        for options in [[], ["-12"], ["-23"], ["-13"], ["--output-delimiter=|"], ["-z"]]:
            yield "comm", [*options, "left", "right"], b"", files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--output", default=Path("differential-report.json"), type=Path)
    args = parser.parse_args()
    candidate = str(args.candidate.resolve(strict=True))
    references = {u: shutil.which(u) for u in UTILITIES}
    if not all(references.values()):
        parser.error("GNU reference executables not found")
    versions = {}
    for util, path in references.items():
        p = subprocess.run([path, "--version"], env=ENV, capture_output=True, timeout=3)
        if p.returncode or b"GNU coreutils" not in p.stdout:
            parser.error(f"{path} is not GNU coreutils")
        versions[util] = p.stdout.decode(errors="replace").splitlines()[0]
    report = {"reference_versions": versions, "candidate": candidate,
              "cases": 0, "matches": 0, "both_failed": 0, "mismatches": []}
    with tempfile.TemporaryDirectory(prefix="coreutils-differential-") as cwd:
        for index, (util, argv, data, files) in enumerate(cases()):
            for name, contents in files.items():
                (Path(cwd) / name).write_bytes(contents)
            ref = run([references[util], *argv], data, cwd)
            actual = run([candidate, util, *argv], data, cwd)
            report["cases"] += 1
            if (ref.get("code") not in (0, None) and actual.get("code") == ref["code"]
                    and ref["stdout"] == actual["stdout"]):
                report["both_failed"] += 1
                continue
            if (ref.get("code") == actual.get("code") == 0
                    and ref["stdout"] == actual["stdout"]
                    and ref["stderr"] == actual["stderr"]):
                report["matches"] += 1
                continue
            report["mismatches"].append({
                "index": index, "utility": util, "args": argv,
                "stdin_base64": encode(data),
                "files_base64": {k: encode(v) for k, v in files.items()},
                "reference": ref, "candidate": actual,
            })
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({**report, "mismatches": len(report["mismatches"])}, indent=2))


if __name__ == "__main__":
    main()
