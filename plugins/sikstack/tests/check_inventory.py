#!/usr/bin/env python3
"""Check inventory: every check the smoke suite passes, as a stable id, so a move of the tests can be proven to drop none.

  python3 -B tests/check_inventory.py capture <logs dir> <plugin dir> [<out>]
      (logs: the folder `run_smoke.py --keep` keeps, one <unit>.log each)
  python3 -B tests/check_inventory.py diff <before.txt> <after.txt> [<cuts.txt>] [--renames 5b=5,22b=22]
      (exit 1 on a missing id no cut line explains, or a cut naming a check that is not live)

Ids, one per line, sorted (anything after two spaces is a note, not part of the id):
  smoke/<test id>/<message>[~k]   each PASS line of the unit logs, under the last `== Test <id>:` header before it;
                                  <message> normalized: parenthesized asides dropped, the checkout id -> <checkout>,
                                  temp paths -> <tmp>, hex runs with a digit -> <hex>, minted id tails -> <id>, digit
                                  runs -> N; the k-th repeat of one id in a test gets ~k
  pins/<hash>[~k]  <first line>   each top-level statement of tests/static_pins*.py (Test 0 runs each as one check),
                                  hashed over its source with whitespace collapsed, so it survives a move to another
                                  file; the k-th repeat of one statement gets ~k
  fixtures/<engine>/<case>  <want>  each case of tests/check_fixtures.mjs's table (EXPECT) whose engine's test passed in
                                  the logs (27b chromium, 27d webkit): those tests print one PASS line for every case
A cut line: `<id> => <replacing id> :: <proof>`. --renames t=s,...: a test split off s (5b off 5) counts as s, so
smoke/5b/<m> matches smoke/5/<m> (repeats are re-numbered across the joined tests).
"""
import ast
import hashlib
import re
import socket
import sys
from collections import Counter
from pathlib import Path

# the PASS line (raw, before normalizing) that says the fixture table of one engine ran green, and its test
FIXTURE_RUNS = {"chromium": ("27b", "the layout check in Chrome (fixtures)"),
                "webkit": ("27d", "the layout check on WebKit 18.2 (fixtures)")}


def norm(msg):
    m = msg.strip()
    host = socket.gethostname().split(".")[0]
    if host:
        m = re.sub(re.escape(host) + r"-[0-9a-f]+", "<checkout>", m)  # a checkout id: <short host>-<hex of a path>
        m = m.replace(host, "<host>")
    prev = None
    while prev != m:  # parenthesized asides carry run-to-run detail (ids, generated-file lists, timings): dropped
        prev, m = m, re.sub(r"\([^()]*\)", "()", m)
    m = re.sub(r"(/private)?/(tmp|var/folders)/[^\s'\"),:;]*", "<tmp>", m)
    m = re.sub(r"\b(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{3,}\b", "<hex>", m)
    m = re.sub(r"\b[0-9a-f]{7,}\b", "<hex>", m)
    m = re.sub(r"\b([PAT]N?)[0-9]+-[a-z0-9]{2,4}\b", "<id>", m)
    m = re.sub(r"[0-9]+", "N", m)
    return re.sub(r"\s+", " ", m)


def numbered(ids):
    """The k-th repeat of one id gets ~k (the first stays bare)."""
    seen, out = Counter(), []
    for i in ids:
        seen[i] += 1
        out.append(i if seen[i] == 1 else f"{i}~{seen[i]}")
    return out


def smoke_ids(logs):
    out, raw = [], []
    for log in sorted(logs.glob("*.log")):
        test, mine = "?", []
        for line in log.read_text(errors="replace").splitlines():
            h = re.match(r"== Test ([0-9A-Za-z]+):", line)
            if h:
                out += numbered(mine)
                test, mine = h.group(1), []
                continue
            if line.startswith("PASS: "):
                mine.append(f"smoke/{test}/{norm(line[6:])}")
                raw.append((test, line[6:]))
        out += numbered(mine)
    return out, raw


def pin_ids(plugin):
    keys, notes = [], {}
    for f in sorted((plugin / "tests").glob("static_pins*.py")):
        src = f.read_text(encoding="utf-8")
        for node in ast.parse(src).body:
            seg = ast.get_source_segment(src, node) or ""
            k = "pins/" + hashlib.sha1(re.sub(r"\s+", " ", seg).strip().encode()).hexdigest()[:12]
            keys.append(k)
            notes.setdefault(k, seg.splitlines()[0][:80] if seg else "")
    return [f"{k}  {notes[k.split('~')[0]]}" for k in numbered(keys)]


def fixture_ids(plugin, raw):
    src = (plugin / "tests" / "check_fixtures.mjs").read_text(encoding="utf-8")
    cases = re.findall(r'"([^"]+)"', re.search(r"^const CASES = \[(.*?)\];", src, re.M | re.S).group(1))
    table = re.search(r"^const EXPECT = \{(.*?)\n\}\[mode\];", src, re.M | re.S).group(1)
    out = []
    for engine, body in re.findall(r"^\s*(\w+): \{(.*?)\n?\s*\},?$", table, re.M | re.S):
        test, line = FIXTURE_RUNS[engine]
        if not any(t == test and m.startswith(line) for t, m in raw):
            continue  # that engine's run did not pass here (or was skipped): its cases are not counted
        pairs = re.findall(r'(?:"([^"]+)"|\b([A-Za-z][\w-]*))\s*:\s*"([\w-]+)"', body)
        want = {(q or b): w for q, b, w in pairs}
        if "...Object.fromEntries(CASES.map(" in body:
            fill = re.search(r'CASES\.map\(\(c\) => \[c, "([\w-]+)"\]\)', body).group(1)
            want.update({c: fill for c in cases})
        out += [f"fixtures/{engine}/{c}  {w}" for c, w in want.items()]
    return out


def read_ids(path):
    return [l.split("  ")[0] for l in Path(path).read_text().splitlines() if l.strip()]


def renamed(ids, renames):
    """Ids of the split-off tests under their source's name, repeats re-numbered across the joined tests."""
    if not renames:
        return set(ids)
    out = []
    for i in ids:
        m = re.match(r"smoke/([0-9A-Za-z]+)/(.*?)(?:~[0-9]+)?$", i)
        if m:
            out.append(f"smoke/{renames.get(m.group(1), m.group(1))}/{m.group(2)}")
        else:
            out.append(i)
    smoke = [i for i in out if i.startswith("smoke/")]
    return set(numbered(sorted(smoke))) | {i for i in out if not i.startswith("smoke/")}


def main(argv):
    if argv[:1] == ["capture"] and len(argv) in (3, 4):
        plugin = Path(argv[2])
        smoke, raw = smoke_ids(Path(argv[1]))
        pins, fixtures = pin_ids(plugin), fixture_ids(plugin, raw)
        ids = smoke + pins + fixtures
        text = "\n".join(sorted(ids)) + "\n"
        if len(argv) == 4:
            Path(argv[3]).write_text(text)
            print(f"ids={len(ids)} smoke={len(smoke)} pins={len(pins)} fixtures={len(fixtures)} "
                  f"repeats={sum(1 for i in smoke if re.search(r'~[0-9]+$', i))} tests={len({i.split('/')[1] for i in smoke})}")
        else:
            print(text, end="")
        return 0
    if argv[:1] == ["diff"]:
        args, renames = list(argv[1:]), {}
        if "--renames" in args:
            k = args.index("--renames")
            spec = args[k + 1] if k + 1 < len(args) else ""
            del args[k:k + 2]
            for pair in filter(None, re.split(r"[,\s]+", spec)):
                new, _, old = pair.partition("=")
                if not new or not old:
                    print(f"--renames wants t=s pairs, not {pair!r}")
                    return 2
                renames[new] = old
        if len(args) not in (2, 3):
            print(__doc__)
            return 2
        raw_before, raw_after = read_ids(args[0]), read_ids(args[1])
        before = renamed(raw_before, renames)
        after = renamed(raw_after, renames)
        cuts = {}
        if len(args) == 3:
            for l in Path(args[2]).read_text().splitlines():
                if " => " in l:
                    a, b = l.split(" => ", 1)
                    cuts[a.strip()] = b
        missing = sorted(before - after)
        unexplained = [m for m in missing if m not in cuts]
        bad_cuts = [m for m in missing if m in cuts and cuts[m].split(" :: ")[0].strip() not in after]
        for m in unexplained:
            print(f"MISSING {m}")
        for m in bad_cuts:
            print(f"CUT NAMES NO LIVE CHECK {m} => {cuts[m]}")
        print(f"before={len(before)} after={len(after)} missing={len(missing)} explained={len(missing) - len(unexplained)} "
              f"unexplained={len(unexplained)} added={len(after - before)}")
        return 1 if unexplained or bad_cuts else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
