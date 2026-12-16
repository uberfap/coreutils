"""Black-box comparison of baseline and candidate fold against GNU 9.12."""
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

gnu, baseline, candidate = [str(Path(p).resolve()) for p in sys.argv[1:]]
env_base = {k: v for k, v in os.environ.items()
            if k not in ("LC_ALL", "LC_CTYPE", "LANG", "LANGUAGE", "POSIXLY_CORRECT")}
locales = {
    "C": {"LC_ALL": "C"},
    "POSIX": {"LC_ALL": "POSIX"},
    "UTF8": {"LC_ALL": "C.UTF-8"},
    "Latin1": {"LC_ALL": "en_US.ISO-8859-1"},
    "all_precedence": {"LC_ALL": "C", "LC_CTYPE": "C.UTF-8", "LANG": "C.UTF-8"},
    "ctype_precedence": {"LC_CTYPE": "C", "LANG": "C.UTF-8"},
    "ctype_utf8": {"LC_CTYPE": "C.UTF-8", "LANG": "C"},
    "empty_all": {"LC_ALL": "", "LC_CTYPE": "C", "LANG": "C.UTF-8"},
    "lang_C": {"LANG": "C"},
}
inputs = [
    b"\xc3\xa9", b"\xc3\xa9a", b"\xe4\xb8\xadx", b"a\xcc\x81b",
    b"a\xc3\xa9:\xce\xb2\n", b"a \xc3\xa9b", b"\xc3\xa9 \xc3\xa9",
    b"\xc3\xa9\tX", b"\xc3\xa9\bX", b"\xc3\xa9\rX",
    b"\xff\xc3\xa9", b"\xc3\xa9\xff", b"\xe9a", b"\xa0a",
    b"\t\0", b"\t\0a", b"\t\0\t\t", b"a\0b", b"\xff\0a", b"\t\0\xff",
    b"a\x1b b", b"\xc3\xa9\n", b"abc def", b"\tX", b"",
    b"a" * 8191 + b"\xc3\xa9b",
]
options = [["-w1"], ["-w2"], ["-w4"], ["-s", "-w4"],
           ["-b", "-w1"], ["-c", "-w1"], ["-c", "-s", "-w4"]]

def run(cmd, env, data):
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=5, env=env)
    return (p.returncode, p.stdout, p.stderr)

def encode(result):
    return {"exit": result[0], "stdout_hex": result[1].hex(),
            "stderr_hex": result[2].hex()}

def main():
    # Verify dispatch and binary identity before counting any discrepancies.
    env = {**env_base, "LC_ALL": "C"}
    for cmd in ([gnu], [baseline, "fold"], [candidate, "fold"]):
        version = run([*cmd, "--version"], env, b"")
        if version[0] != 0 or not version[1] or version[2]:
            raise RuntimeError(f"invalid executable {cmd}: {version!r}")
        control = run([*cmd, "-w2"], env, b"abc")
        if control != (0, b"ab\nc", b""):
            raise RuntimeError(f"dispatch control failed for {cmd}: {control!r}")
    report = {"cases": 0, "fixed": 0, "regressed": 0, "unchanged_mismatch": 0,
              "changed_mismatch": 0, "both_match": 0, "locales": {}, "differences": []}
    for name, overrides in locales.items():
        env = {**env_base, **overrides}
        charmap = subprocess.run(["locale", "charmap"], capture_output=True, env=env, check=True)
        if charmap.stderr:
            raise RuntimeError(f"unavailable locale: {name}: {charmap.stderr!r}")
        encoding = charmap.stdout.decode().strip()
        if name == "Latin1" and encoding != "ISO-8859-1":
            raise RuntimeError(f"Latin1 locale not active: {encoding}")
        stats = {"charmap": encoding, "cases": 0, "fixed": 0, "regressed": 0,
                 "unchanged_mismatch": 0, "changed_mismatch": 0, "both_match": 0}
        for data, args in itertools.product(inputs, options):
            a = run([gnu, *args], env, data)
            b = run([baseline, "fold", *args], env, data)
            c = run([candidate, "fold", *args], env, data)
            if a == b == c:
                key = "both_match"
            elif a == c:
                key = "fixed"
            elif a == b:
                key = "regressed"
            elif b == c:
                key = "unchanged_mismatch"
            else:
                key = "changed_mismatch"
            for target in (stats, report):
                target[key] += 1
                target["cases"] += 1
            if key != "both_match":
                report["differences"].append({"locale": name, "args": args,
                    "input_hex": data.hex(), "classification": key,
                    "gnu": encode(a), "baseline": encode(b), "candidate": encode(c)})
        report["locales"][name] = stats
    Path("fold-differential.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "differences"}, indent=2))
    if report["regressed"] or report["changed_mismatch"]:
        sys.exit("Candidate introduced or changed discrepancies; inspect evidence.")

if __name__ == "__main__":
    main()
