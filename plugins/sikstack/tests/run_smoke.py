#!/usr/bin/env python3
"""Run the sikstack smoke suite as independent units in parallel processes.

A unit is a test with every test it needs (smoke.sh --list): the tests joined by a need run in one process, in suite
order, and never split. Each unit runs as `bash smoke.sh <ids...>` with its own TMPDIR and log, as many at once as
there are CPUs (longest first, by the seconds below). One line per unit as it ends (its ids, seconds, PASS and FAIL
counts), then the wall clock; on a failure, the failing units' FAIL lines and log paths, exit 1; else the suite's own
ALL SIKSTACK SMOKE TESTS PASSED, exit 0.

  python3 plugins/sikstack/tests/run_smoke.py                  (alone in its shell call, like smoke.sh)
  python3 plugins/sikstack/tests/run_smoke.py --shard 2/3      (the 2nd of 3 weight-balanced shards: CI's jobs)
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
# Seconds per test on the operator's Mac at the base (the suite run alone; 22 on the suite's clock, the header's
# SIKSTACK_TEST_TIME_SCALE; 47 with the Library's tests, run alone after 0.18.0 merged in); only the scheduling order
# and the shards read them. A test not named here weighs DEFAULT_WEIGHT and still runs.
WEIGHTS = {
    "0": 1.2, "0b": 2.0, "0u": 1.0, "5": 10.0, "5b": 10.1, "9": 1.0, "10": 1.1, "10b": 9.8, "10d": 5.2, "10e": 3.3, "10f": 2.2, "10i": 10.1,
    "10j": 19.2, "10k": 8.9, "10h": 3.1, "11": 1.2, "13": 1.9, "14": 5.5, "17": 8.4, "19": 20.8, "20": 30.0,
    "21": 4.1, "22": 14.0, "22b": 23.5, "23": 14.7, "34": 8.2, "35": 14.7, "24": 7.4, "25": 8.9, "26": 5.9, "27": 6.0,
    "27b": 25.0, "27c": 34.0, "27d": 14.0, "28": 36.9, "29": 6.0, "29b": 4.6, "30": 3.2, "31": 6.5, "32": 8.1, "33": 5.0, "33b": 3.9,
    "39": 4.5, "36": 3.3, "37": 2.7, "38": 4.0, "40": 12.7, "41": 3.2, "42": 11.4, "43": 12.3, "44": 6.7,
    "45": 18.5, "46": 7.6, "47": 22.1, "48": 2.0, "49": 9.0, "50": 5.4, "51": 1.0, "52": 13.0, "53": 30.0,
    "54": 10.8, "55": 12.0, "57": 8.0, "66": 154.7,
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
