"""Smoke Test 22b's sf_capped: one engine command behind HTTPS_PROXY (none: ""), its cloud time timed in-process
(tests/cloud_timed_run.py), cut at 40 s.

    python3 tests/cloud_capped_run.py <out> <cloud out> <proxy> <command> [args]   (ENG, ADP: the engine and adapter entries)
Its output goes to <out>, its cloud time to <cloud out> (cloud_timed_run's line); prints "<rc|killed> <ms>"."""
import os, subprocess, sys, time
out, cloud_out, proxy, args = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
env = dict(os.environ, HTTPS_PROXY=proxy, https_proxy=proxy) if proxy else dict(os.environ)
for k in ("NO_PROXY", "no_proxy", "ALL_PROXY", "all_proxy"):
    env.pop(k, None)
t = time.monotonic()
timed = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cloud_timed_run.py")
p = subprocess.Popen([sys.executable, timed, cloud_out] + args, env=env, stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
try:
    data, _ = p.communicate(b"{}" if args[:1] == ["compact-resume"] else b"", timeout=40)
    rc = p.returncode
except subprocess.TimeoutExpired:
    p.kill()
    data, _ = p.communicate()
    rc = "killed"
open(out, "wb").write(data)
print(f"{rc} {(time.monotonic() - t) * 1000:.0f}")
