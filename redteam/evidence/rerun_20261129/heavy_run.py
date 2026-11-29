#!/usr/bin/env python3
"""Heavy evidence run for the docs-parity red team (2026-11-29, owner approved the assessment table with "做").

usage: heavy_run.py <export_root> [suite|socket|parity|all]

Runs, one process at a time, on the isolated export of release e4204ed (git archive, not the release checkout):
  suite  : every scripts/test_*.js (node) and every socket-free scripts/test_*.py, then scripts/sim_team_headless.py,
           with the same file lists and skip rules as scripts/run_full_suite.sh (SOCKET_TESTS, PK_SKIP);
           files added to the export by the main line (EXTRA_NOT_IN_RELEASE) are skipped and logged as such
  socket : the scripts/test_*.py files that run_full_suite.sh skips as "needs sockets", one by one (cd scripts; python3 -B <file>)
  parity : python3 -B scripts/rear_rear_weather_wind.py (full grid, no --coarse)

Guards (from the assessment table): every command is its own process group; per-test timeout 300 s (parity 1200 s);
the whole process tree's resident memory is sampled every 0.25 s; a tree above 2048 MB, or system free memory under 20 %
(memory_pressure -Q, checked every 5 s), kills the tree and stops the run (exit 3). Children get TMPDIR inside the export.
Resumable: labels already in heavy_results.jsonl are skipped. Output of each command goes to heavy_out/<label>.txt.
Log: heavy_run.log (failures start with ERROR). Exit 0 all passed, 1 some failed, 2 usage, 3 stopped by a guard.
"""
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time

EV = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(EV, "heavy_run.log")
RESULTS = os.path.join(EV, "heavy_results.jsonl")
OUT_DIR = os.path.join(EV, "heavy_out")
RSS_LIMIT_MB = 2048
# headless-Chrome tests (they spawn Chrome through scripts/measure_phone_layout.mjs or their own helper): the first run measured
# test_lobby_browser.js at 2,446 MB (four pages) and stopped on the 2,048 MB line; a higher line for these nine only needs the owner's word
RENDER_TESTS = {"test_invite_panel_fit.js", "test_lobby_browser.js", "test_late_join_page.js", "test_overlay_reachability.js",
                "test_phone_layout.js", "test_safe_area_center.js", "test_side_chooser_layout.js", "test_start_screen_hidden.js",
                "test_start_screen_fit.js"}
RENDER_RSS_LIMIT_MB = int(os.environ.get("PK_RENDER_RSS_MB", str(RSS_LIMIT_MB)))
FREE_MIN_PCT = 20
TEST_TIMEOUT = 300
PARITY_TIMEOUT = 1200
EXTRA_NOT_IN_RELEASE = {"test_page_relay_pair_all8_variant.js", "test_page_relay_pair_all8_counted.js"}
PATH_PREFIX = "/opt/anaconda3/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


class GuardStop(Exception):
    pass


def now():
    return time.strftime("%F %T")


def log(line, error=False):
    text = ("ERROR " if error else "") + now() + " " + line
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print(text, flush=True)


def free_pct():
    try:
        out = subprocess.run(["/usr/bin/memory_pressure", "-Q"], capture_output=True, text=True, timeout=10).stdout
        match = re.search(r"free percentage:\s*(\d+)%", out)
        return int(match.group(1)) if match else None
    except (OSError, subprocess.SubprocessError):
        return None


def process_table():
    """(pid, ppid, pgid, rss_kb) of every live process; zombies (state Z) are left out: they hold no memory and
    macOS answers a signal to a group that holds only zombies with EPERM (first run 2026-11-29 21:04 stopped on that)."""
    out = subprocess.run(["/bin/ps", "-A", "-o", "pid=,ppid=,pgid=,rss=,state="], capture_output=True, text=True, timeout=10).stdout
    rows = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 5 and all(p.isdigit() for p in parts[:4]) and not parts[4].startswith("Z"):
            rows.append(tuple(int(p) for p in parts[:4]))
    return rows


def tree_rss_mb(root_pid, pgid):
    rows = process_table()
    children = {}
    for pid, ppid, _, _ in rows:
        children.setdefault(ppid, []).append(pid)
    members, stack = set(), [root_pid]
    while stack:
        pid = stack.pop()
        if pid in members:
            continue
        members.add(pid)
        stack.extend(children.get(pid, []))
    members.update(pid for pid, _, group, _ in rows if group == pgid)
    return sum(rss for pid, _, _, rss in rows if pid in members) / 1024.0


def leftovers(pgid):
    return [pid for pid, _, group, _ in process_table() if group == pgid]


def kill_group(pgid):
    """SIGTERM then SIGKILL to the group; on EPERM fall back to signalling each live member. Returns the live pids left."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if not leftovers(pgid):
            return []
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return []
        except PermissionError:
            for pid in leftovers(pgid):
                try:
                    os.kill(pid, sig)
                except (ProcessLookupError, PermissionError) as exc:
                    log("WARN signal %d to pid %d in group %d: %s" % (sig, pid, pgid, exc))
        time.sleep(2)
    left = leftovers(pgid)
    if left:
        log("still alive after SIGKILL in group %d: %s" % (pgid, left), error=True)
    return left


def done_labels():
    labels = set()
    if os.path.exists(RESULTS):
        with open(RESULTS, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    record = json.loads(line)
                    if not str(record.get("status", "")).startswith("STOP"):   # a guard stop is rerun on resume
                        labels.add(record["label"])
    return labels


def run_one(label, cmd, cwd, timeout, env, rss_limit=RSS_LIMIT_MB):
    out_path = os.path.join(OUT_DIR, label.replace("/", "_") + ".txt")
    start = time.time()
    peak, status, rc = 0.0, None, None
    next_mem_check = 0.0
    with open(out_path, "wb") as out:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        pgid = proc.pid
        try:
            while True:
                rc = proc.poll()
                if rc is not None:
                    break
                elapsed = time.time() - start
                peak = max(peak, tree_rss_mb(proc.pid, pgid))
                if peak > rss_limit:
                    status = "STOP_RSS"
                    break
                if elapsed >= next_mem_check:
                    free = free_pct()
                    next_mem_check = elapsed + 5
                    if free is not None and free < FREE_MIN_PCT:
                        status = "STOP_FREE_%d" % free
                        break
                if elapsed > timeout:
                    status = "TIMEOUT"
                    break
                time.sleep(0.25)
        finally:
            if rc is None:
                kill_group(pgid)
                proc.wait()
                rc = proc.returncode
    left = leftovers(pgid)
    if left:
        still = kill_group(pgid)
        if still:
            status = "STOP_LEFTOVER"
    secs = time.time() - start
    data = open(out_path, "rb").read()
    lines = [l for l in data.decode("utf-8", "replace").splitlines() if l.strip()]
    last = lines[-1][:160] if lines else ""
    if status is None:
        status = "PASS" if rc == 0 else "FAIL"
    record = {"label": label, "cmd": cmd, "cwd": cwd, "rc": rc, "status": status, "secs": round(secs, 1),
              "peak_tree_rss_mb": round(peak), "out_sha16": hashlib.sha256(data).hexdigest()[:16], "last": last,
              "leftover_pids": left, "ended": now()}
    with open(RESULTS, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    log("%s %s rc=%s secs=%.1f peak_mb=%d sha16=%s%s | %s" % (
        status, label, rc, secs, peak, record["out_sha16"], " LEFTOVER=%s" % left if left else "", last),
        error=status != "PASS")
    if status.startswith("STOP"):
        raise GuardStop(status)
    return status


def socket_tests(root):
    text = open(os.path.join(root, "scripts", "run_full_suite.sh"), encoding="utf-8").read()
    match = re.search(r"SOCKET_TESTS=\(([^)]*)\)", text)
    if not match:
        raise SystemExit("ERROR SOCKET_TESTS list not found in run_full_suite.sh")
    return match.group(1).split()


def jobs(root, phase):
    scripts = os.path.join(root, "scripts")
    skip_socket = set(socket_tests(root))
    pk_skip = set(os.environ.get("PK_SKIP", "").split())
    js = sorted(f for f in os.listdir(scripts) if f.startswith("test_") and f.endswith(".js"))
    py = sorted(f for f in os.listdir(scripts) if f.startswith("test_") and f.endswith(".py"))
    out = []
    if phase in ("suite", "all"):
        for f in js:
            if f in EXTRA_NOT_IN_RELEASE:
                out.append(("skip", "suite/" + f, "added to the export by the main line, not in release e4204ed"))
            elif f in pk_skip:
                out.append(("skip", "suite/" + f, "PK_SKIP"))
            else:
                out.append(("run", "suite/" + f, ["node", "scripts/" + f], root, TEST_TIMEOUT))
        for f in py:
            if f in skip_socket:
                continue
            out.append(("run", "suite/" + f, ["python3", "-B", f], scripts, TEST_TIMEOUT))
        out.append(("run", "suite/sim_team_headless.py", ["python3", "-B", "scripts/sim_team_headless.py"], root, TEST_TIMEOUT))
    if phase in ("socket", "all"):
        for f in py:
            if f in skip_socket:
                out.append(("run", "socket/" + f, ["python3", "-B", f], scripts, TEST_TIMEOUT))
    if phase in ("parity", "all"):
        out.append(("run", "parity/rear_rear_weather_wind_full", ["python3", "-B", "scripts/rear_rear_weather_wind.py"], root, PARITY_TIMEOUT))
    return out


def main():
    if len(sys.argv) not in (2, 3) or (len(sys.argv) == 3 and sys.argv[2] not in ("suite", "socket", "parity", "all")):
        print(__doc__)
        return 2
    root = os.path.abspath(sys.argv[1])
    phase = sys.argv[2] if len(sys.argv) == 3 else "all"
    if not os.path.isfile(os.path.join(root, "scripts", "run_full_suite.sh")):
        print("ERROR not an export root: %s" % root)
        return 2
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = os.path.join(root, "_tmp_heavy_run")
    os.makedirs(tmp, exist_ok=True)
    env = dict(os.environ, TMPDIR=tmp, PATH=PATH_PREFIX, PYTHONDONTWRITEBYTECODE="1")
    versions = []
    for exe in (["python3", "--version"], ["node", "--version"]):
        try:
            versions.append(subprocess.run(exe, capture_output=True, text=True, env=env, timeout=20).stdout.strip())
        except (OSError, subprocess.SubprocessError) as exc:
            versions.append("%s: %s" % (exe[0], exc))
    log("START phase=%s root=%s free_pct=%s versions=%s pk_skip=%r rss_limit_mb=%d render_rss_limit_mb=%d" % (
        phase, root, free_pct(), versions, os.environ.get("PK_SKIP", ""), RSS_LIMIT_MB, RENDER_RSS_LIMIT_MB))
    already = done_labels()
    counts = {}
    try:
        for job in jobs(root, phase):
            label = job[1]
            if label in already:
                continue
            if job[0] == "skip":
                with open(RESULTS, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"label": label, "status": "SKIP", "reason": job[2], "ended": now()}) + "\n")
                log("SKIP %s | %s" % (label, job[2]))
                counts["SKIP"] = counts.get("SKIP", 0) + 1
                continue
            _, label, cmd, cwd, timeout = job
            limit = RENDER_RSS_LIMIT_MB if label.split("/")[-1] in RENDER_TESTS else RSS_LIMIT_MB
            status = run_one(label, cmd, cwd, timeout, env, limit)
            counts[status] = counts.get(status, 0) + 1
    except GuardStop as stop:
        log("STOPPED by guard %s; counts this run=%s" % (stop, counts), error=True)
        return 3
    except KeyboardInterrupt:
        log("STOPPED by Ctrl-C; counts this run=%s" % counts, error=True)
        return 3
    failed = sum(v for k, v in counts.items() if k not in ("PASS", "SKIP"))
    log("DONE phase=%s counts this run=%s free_pct=%s" % (phase, counts, free_pct()), error=failed > 0)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
