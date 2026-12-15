#!/usr/bin/env python3
"""Run the sikstack smoke suite as independent units in parallel processes.

A unit is a test with every test it needs (smoke.sh --list): the tests joined by a need run in one process, in suite
order, and never split. Each unit runs as `bash smoke.sh <ids...>` with its own TMPDIR and log, as many at once as
there are CPUs (longest first, by the seconds below). One line per unit as it ends (its ids, seconds, PASS and FAIL
counts), then the wall clock; on a failure, the failing units' FAIL lines and log paths, exit 1; else the suite's own
ALL SIKSTACK SMOKE TESTS PASSED, exit 0.

  python3 plugins/sikstack/tests/run_smoke.py                  (alone in its shell call, like smoke.sh)
  python3 plugins/sikstack/tests/run_smoke.py --shard 2/4      (the 2nd of 4 weight-balanced shards: CI's jobs)
  python3 plugins/sikstack/tests/run_smoke.py --list-units [--shard i/N]   (the plan, nothing run)
  options: -j N (units at once; default: the CPU count), --keep (keep the logs on success), --smoke <smoke.sh>

Python 3.9 standard library only.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
# Seconds per test as CI's smoke jobs measure them (ubuntu-latest, 2 units at once per job): the mean of each unit's
# time in the sikstack runs 49443677624 and 49444633652 (2026-12-15), a unit of several tests split by their earlier
# local proportions, Test 66's old block by its four files' times alone (now 66, 66b, 66c, 66d). Shards run only in
# CI, so they balance on CI's clock (27b-27d take 0.1 s there). Only the scheduling order and the shards read
# them. A test not named here weighs DEFAULT_WEIGHT and still runs.
WEIGHTS = {
    "0": 1.6, "0b": 3.3, "0u": 1.0, "5": 12.0, "5b": 12.1, "9": 1.2, "10": 1.3, "10b": 11.8, "10d": 6.3, "10e": 4.0,
    "10f": 2.6, "10i": 12.7, "10j": 23.2, "74": 2.6, "75": 3.3, "10k": 9.6, "10h": 3.3, "11": 1.4, "62": 45.5,
    "13": 2.7, "14": 9.8, "17": 9.0, "19": 17.4, "20": 37.0, "21": 5.8, "22": 14.1, "22b": 35.8, "23": 14.1, "34": 8.1,
    "35": 18.1, "24": 9.7, "25": 11.8, "26": 7.2, "27": 9.2, "27b": 0.1, "27c": 0.1, "27d": 0.1, "28": 36.9,
    "29": 39.2, "29b": 30.1, "30": 4.2, "31": 6.6, "32": 10.8, "33": 6.7, "33c": 13.5, "33b": 5.3, "39": 4.0, "36": 3.5,
    "37": 4.2, "38": 11.3, "40": 16.3, "41": 4.1, "42": 14.9, "43": 21.9, "44": 8.1, "45": 32.2, "46": 9.6, "47": 51.7,
    "48": 4.7, "49": 15.1, "50": 10.6, "51": 0.8, "52": 16.7, "53": 25.5, "54": 27.1, "55": 112.1, "56": 34.5,
    "66": 71.7, "66b": 137.9, "66c": 77.9, "66d": 4.9, "71": 1.2, "57": 8.6, "61": 31.9, "58": 9.6, "59": 11.4,
    "60": 8.2, "63": 9.2, "70": 2.5, "69": 14.6, "72": 3.2, "77": 8.1, "78": 14.2, "76": 11.8,
}
DEFAULT_WEIGHT = 10.0


def refuse(msg):
    print(f"run_smoke: {msg}")
    sys.exit(2)


def read_list(smoke):
    """smoke.sh --list: [(id, [needs...])] in suite order."""
    p = subprocess.run(["bash", smoke, "--list"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if p.returncode != 0:
        refuse(f"smoke.sh --list failed (rc {p.returncode}): {p.stdout.strip()[:200]}")
    tests = []
    for line in p.stdout.splitlines():
        t, _, rest = line.partition(":")
        tests.append((t.strip(), rest.split()))
    return tests


def make_units(tests):
    """The tests joined by a need, each group one unit, in suite order."""
    order = [t for t, _ in tests]
    parent = {t: t for t in order}

    def find(t):
        while parent[t] != t:
            parent[t] = parent[parent[t]]
            t = parent[t]
        return t

    for t, needs in tests:
        for n in needs:
            if n not in parent:
                refuse(f"test {t} needs {n}, which smoke.sh --list does not name")
            parent[find(n)] = find(t)
    groups = {}
    for t in order:
        groups.setdefault(find(t), []).append(t)
    units = sorted(groups.values(), key=lambda u: order.index(u[0]))
    flat = [t for u in units for t in u]
    if sorted(flat) != sorted(order) or len(flat) != len(set(flat)):
        refuse("the units are not exactly smoke.sh's list")
    return units


def weight(unit):
    return sum(WEIGHTS.get(t, DEFAULT_WEIGHT) for t in unit)


def shards(units, n):
    """n weight-balanced partitions: heaviest unit first onto the lightest shard (ties: the lower index)."""
    parts = [[] for _ in range(n)]
    loads = [0.0] * n
    for u in sorted(units, key=lambda u: (-weight(u), u[0])):
        k = min(range(n), key=lambda i: (loads[i], i))
        parts[k].append(u)
        loads[k] += weight(u)
    return parts


def run_unit(smoke, unit, root, env):
    name = "-".join(unit)
    tmp = os.path.join(root, unit[0])
    os.makedirs(tmp)
    log = os.path.join(root, f"{name}.log")
    e = dict(env, TMPDIR=tmp)
    t0 = time.monotonic()
    with open(log, "w") as f:
        rc = subprocess.run(["bash", smoke, *unit], stdout=f, stderr=subprocess.STDOUT, env=e).returncode
    secs = time.monotonic() - t0
    shutil.rmtree(tmp, ignore_errors=True)
    text = open(log, errors="replace").read()
    passes = len(re.findall(r"^PASS: ", text, re.M))
    fails = re.findall(r"^FAIL: .*$", text, re.M)
    return unit, rc, secs, passes, fails, log


def main():
    ap = argparse.ArgumentParser(description="Run the sikstack smoke suite as parallel units.")
    ap.add_argument("--shard", help="i/N: run only the i-th of N weight-balanced shards")
    ap.add_argument("--list-units", action="store_true", help="print the units (and shards) without running them")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 4, help="units at once (default: the CPU count)")
    ap.add_argument("--keep", action="store_true", help="keep the logs folder on success")
    ap.add_argument("--smoke", default=os.path.join(HERE, "smoke.sh"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    smoke = os.path.abspath(a.smoke)

    units = make_units(read_list(smoke))
    n, i = 1, 1
    if a.shard:
        m = re.fullmatch(r"(\d+)/(\d+)", a.shard)
        if not m or not 1 <= int(m.group(1)) <= int(m.group(2)):
            refuse(f"--shard wants i/N with 1 <= i <= N, not {a.shard}")
        i, n = int(m.group(1)), int(m.group(2))
    parts = shards(units, n)
    union = sorted(t for p in parts for u in p for t in u)
    if union != sorted(t for u in units for t in u):
        refuse(f"the {n} shards' union is not smoke.sh's list")
    mine = parts[i - 1]
    if not mine:
        refuse(f"shard {i}/{n} has no units (smoke.sh has {len(units)}): use N <= {len(units)}")

    if a.list_units:
        for k, p in enumerate(parts, 1):
            if a.shard and k != i:
                continue
            print(f"shard {k}/{n}: {len(p)} units, weight {sum(weight(u) for u in p):.0f}s")
            for u in p:
                print(f"  {' '.join(u)}  ({weight(u):.0f}s)")
        return 0

    env = dict(os.environ)
    env.setdefault("SMOKE_PLUGIN_DIR", os.path.dirname(HERE))
    # a short root: playwright-cli's socket folder sits under TMPDIR and refuses a path over ~100 bytes
    base = min((d for d in (tempfile.gettempdir(), "/tmp") if os.path.isdir(d) and os.access(d, os.W_OK)), key=len)
    root = tempfile.mkdtemp(prefix="sks-", dir=base)
    label = f" (shard {i}/{n})" if a.shard else ""
    print(f"smoke: {len(mine)} units{label}, {max(1, a.j)} at once, logs in {root}", flush=True)
    t0 = time.monotonic()
    results = []
    with ThreadPoolExecutor(max_workers=max(1, a.j)) as pool:
        futs = [pool.submit(run_unit, smoke, u, root, env) for u in sorted(mine, key=lambda u: -weight(u))]
        for fut in as_completed(futs):
            unit, rc, secs, passes, fails, log = fut.result()
            results.append((unit, rc, fails, log))
            mark = "ok" if rc == 0 and not fails else f"FAILED (rc {rc})"
            print(f"  {' '.join(unit):<34} {secs:6.1f}s  PASS {passes:3d}  FAIL {len(fails)}  {mark}", flush=True)
    wall = time.monotonic() - t0
    print(f"wall clock: {wall:.1f}s")
    broken = [(u, rc, fails, log) for u, rc, fails, log in results if rc != 0 or fails]
    if broken:
        for u, rc, fails, log in broken:
            print(f"\n== unit {' '.join(u)} (rc {rc}), log {log}")
            tail = open(log, errors="replace").read().rstrip("\n").split("\n")[-3:]
            for f in fails or ["(no FAIL line; the log ends:)", *tail]:
                print(f)
        print(f"\n{len(broken)} UNIT(S) FAILED")
        return 1
    if a.keep:
        print(f"logs kept in {root}")
    else:
        shutil.rmtree(root, ignore_errors=True)
    print("ALL SIKSTACK SMOKE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
