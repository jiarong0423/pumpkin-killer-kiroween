#!/usr/bin/env python3
"""Public numbers must equal the output of the command they cite (red team docs_parity 2026-11-29, rows 7, 9, 2, 13, 14).

The README, JUDGES, Kiro usage note and Devpost draft once quoted hit rates copied from a code comment (0.332 / 0.462) while the
cited command printed 0.319 / 0.486, and the machine gate checked nothing because these files carry no file:line citations.
This check reads each number from its source and looks for it in the public files.

usage: python3 -B scripts/check_public_numbers.py [--run] [--hit-rates FILE] [--learning FILE] [--parity FILE] [--suite-log FILE]
  --run        run the two light commands itself (node scripts/test_page_ai_hit_rates.js about 30 s, eval_agent_learning.py under 1 s)
  --hit-rates / --learning   saved output of those commands instead of --run
  --parity     saved output of python3 -B scripts/rear_rear_weather_wind.py (full grid, minutes; not run here)
  --suite-log  logs_local/full_suite.log (or a copy) from zsh scripts/run_full_suite.sh
Checks without a source given are reported as SKIP, never as passed. Exit 0 when nothing failed and at least one number was
checked, 1 on any failure, 2 on usage errors.
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = ["README.md", "JUDGES.md", "docs/KIRO_USAGE_20261116.md", "docs/release_drafts/DEVPOST_TEXT.md"]
RETIRED = [   # phrases that were wrong and were removed; seeing one again is a failure
    ("0.332", "old normal hit rate copied from a comment"), ("0.462", "old hard hit rate copied from a comment"),
    ("both directions", "only left-to-right is compared with the engine; right-to-left is the page's own mirror"),
    ("testbed", "the learning script is one scripted agent, offline"), ("turn-clock", "the learning script freezes the clock"),
    ("varies by run", "the learning script uses fixed seeds"), ("2-match mixed 3v3 E2E", "dropped from the release README in 85a5026"),
    ("PageJudgeRelay` + Node.js 22)", "Node.js entered the container on 2026-11-26, after the 2026-11-24 container check"),
    ("20--80 percent", "the balance bound is 8 to 80 percent"),
    ("normal 33.2", "old normal hit rate in percent (R2B-F1)"), ("hard 46.2", "old hard hit rate in percent (R2B-F1)"),
    ("and played it", "the live MCP agent joined the lobby and left before the match (R2B-F3)"),
    ("every hero pair", "the pair test runs 16 of the 36 hero pairs (R2B-F2)"),
    ("inside 60 seconds", "the seat grace is 120 s by default (R2A P2-01)"), ("work in live rooms", "README:20 said more than the evidence (R3B-3)"), ("fog) changing the flight", "only wind and storm change the flight (R2A P2-10)"),
]
failures, checked, skipped = [], 0, []


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def fail(msg):
    failures.append(msg)
    print("ERROR " + msg)


def present(rel):
    """The Devpost draft lives only in the dev repository (docs/release_drafts/ is not published); skip what a tree does not have."""
    if os.path.exists(os.path.join(ROOT, rel)):
        return True
    if rel not in skipped:
        skipped.append(rel)
        print("SKIP %s: not in this tree" % rel)
    return False


def expect(files, needle, what):
    global checked
    for rel in files:
        if not present(rel):
            continue
        checked += 1
        if needle not in read(rel):
            fail("%s: %r not found in %s" % (what, needle, rel))


def run(cmd):
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        fail("command failed (%d): %s | %s" % (proc.returncode, " ".join(cmd), (proc.stdout + proc.stderr).strip()[-200:]))
    return proc.stdout + proc.stderr


def source(path, cmd, args_run, label):
    if path:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    if args_run and cmd:
        return run(cmd)
    skipped.append(label)
    print("SKIP %s: no source given" % label)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--hit-rates")
    parser.add_argument("--learning")
    parser.add_argument("--parity")
    parser.add_argument("--suite-log")
    args = parser.parse_args()
    global checked

    for rel in PUBLIC:
        if not present(rel):
            continue
        text = read(rel)
        for phrase, why in RETIRED:
            checked += 1
            if phrase in text:
                fail("retired phrase %r in %s (%s)" % (phrase, rel, why))

    out = source(args.hit_rates, ["node", "scripts/test_page_ai_hit_rates.js"], args.run, "hit rates")
    if out is not None:
        m = re.search(r"easy (\d\.\d+), normal (\d\.\d+), hard (\d\.\d+)", out)
        if not m:
            fail("hit rates: output line not found")
        else:
            for value in m.groups():
                expect(["README.md", "JUDGES.md"], value, "hit rate")
                expect(["docs/release_drafts/DEVPOST_TEXT.md"], "%.1f" % (float(value) * 100), "hit rate in percent")

    out = source(args.learning, ["python3", "-B", "scripts/eval_agent_learning.py"], args.run, "learning curve")
    if out is not None:
        m = re.search(r"mean error rounds 1-\d+: ([\d.]+) px \| rounds \d+-\d+: ([\d.]+) px", out)
        if not m:
            fail("learning curve: summary line not found")
        else:
            first, second = (str(round(float(v))) + " px" for v in m.groups())
            expect(["README.md", "JUDGES.md", "docs/release_drafts/DEVPOST_TEXT.md"], first, "learning curve rounds 1-5")
            expect(["README.md", "JUDGES.md", "docs/release_drafts/DEVPOST_TEXT.md"], second, "learning curve rounds 6-10")

    # every repository path the public text cites must exist in this tree (R3A/R3B P1: a cited evidence file was missing from the release)
    path_re = re.compile(r"`((?:scripts|docs|redteam|deploy|js|css|shared|assets|\.kiro)/[A-Za-z0-9_./-]+)`")
    for rel in ("README.md", "JUDGES.md"):
        if not present(rel):
            continue
        for cited in sorted(set(path_re.findall(read(rel)))):
            if any(ch in cited for ch in "*{}<>"):
                continue
            checked += 1
            if not os.path.exists(os.path.join(ROOT, cited.rstrip("/"))):
                fail("%s cites %s, which is not in this tree" % (rel, cited))

    names = os.listdir(os.path.join(ROOT, "scripts"))
    js, mjs, py = (sum(1 for n in names if n.startswith("test_") and n.endswith(ext)) for ext in (".js", ".mjs", ".py"))
    expect(["README.md"], "**%d `test_*` scripts** (`%d JS + %d MJS + %d Python`)" % (js + mjs + py, js, mjs, py), "test file count")

    props = read("scripts/test_properties.js")
    m = re.search(r"rate >= 0\.(\d+) && rate <= 0\.(\d+)", props)
    if not m:
        fail("balance band: bound not found in scripts/test_properties.js")
    else:
        low, high = (round(float("0." + g) * 100) for g in m.groups())   # 0.08 -> 8, 0.8 -> 80, 0.085 -> 8.5 rounds to 8 (R2A P2-15)
        expect(["docs/KIRO_USAGE_20261116.md"], "%d--%d percent" % (low, high), "balance band")

    out = source(args.parity, None, False, "flight parity")
    if out is not None:
        m = re.search(r"shots per direction (\d+) \| page/engine \+ mirror mismatches (\d+)", out)
        if not m:
            fail("flight parity: summary line not found")
        else:
            shots, bad = int(m.group(1)), int(m.group(2))
            expect(["README.md", "JUDGES.md"], "{:,}".format(shots), "parity shot count")
            if bad != 0:
                fail("flight parity: %d mismatches in the output, the public text says 0" % bad)
            expect(["README.md", "JUDGES.md"], "0 mismatches", "parity mismatches")

    out = source(args.suite_log, None, False, "full suite")
    if out is not None:
        lines = out.splitlines()
        npass = sum(1 for l in lines if l.startswith("PASS "))
        nfail = sum(1 for l in lines if l.startswith("FAIL "))
        # the log must come from this tree (R2B-F4): run_full_suite.sh runs every test_*.js, every test_*.py not in SOCKET_TESTS, and sim_team_headless.py
        suite_sh = read("scripts/run_full_suite.sh")
        m = re.search(r"SOCKET_TESTS=\(([^)]*)\)", suite_sh)
        socket = set(m.group(1).split()) if m else set()
        expected = js + sum(1 for n in names if n.startswith("test_") and n.endswith(".py") and n not in socket) + 1
        checked += 1
        if npass + nfail != expected:
            fail("full suite: the log has %d PASS/FAIL lines but this tree's run_full_suite.sh would run %d; the log is from another tree" % (npass + nfail, expected))
        claim = "%d PASS, %d FAIL" % (npass, nfail)
        expect(["README.md", "JUDGES.md", "docs/release_drafts/DEVPOST_TEXT.md"], claim, "full suite")

    print("check_public_numbers: %d checks, %d failed, skipped: %s" % (checked, len(failures), ", ".join(skipped) or "none"))
    if checked == 0:
        print("ERROR nothing was checked")
        return 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
