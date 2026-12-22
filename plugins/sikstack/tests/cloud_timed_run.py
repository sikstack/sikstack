"""Smoke Tests 22 and 22b's sf_timed (and sf_capped's child): one engine command (compact-resume: the adapter's)
with its cloud time timed in-process.

    python3 tests/cloud_timed_run.py <out> <command> [args]   (ENG, ADP: the engine and adapter entries)
<out> gets "<cloud ms|none> <requests>": the whole time inside the engine's cloud boundary (wf_cloud_boundary.cloud_run,
from its entry to its return: the lock wait, every request, the command's own run and every wait or write around them);
"none" when the boundary was never crossed."""
import importlib.util, os, sys, time
sys.dont_write_bytecode = True
out, args = sys.argv[1], sys.argv[2:]
entry = os.environ["ADP"] if args[:1] == ["compact-resume"] else os.environ["ENG"]
spec = importlib.util.spec_from_file_location("workflow_entry", entry)
mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_entry"] = mod
spec.loader.exec_module(mod)
cloud, boundary = sys.modules["wf_cloud"], sys.modules["wf_cloud_boundary"]  # the cloud parts the entry imported
real_exchange, real_run = cloud.CloudLink._exchange, boundary.cloud_run
runs, requests = [], [0]  # each boundary's time, the request count
def exchange(self, *a, **k):
    requests[0] += 1
    return real_exchange(self, *a, **k)
def run(run_args, tokens):
    t = time.monotonic()
    try:
        return real_run(run_args, tokens)
    finally:
        runs.append(time.monotonic() - t)
cloud.CloudLink._exchange = exchange
for m in list(sys.modules.values()):  # every module holding the boundary's name (workflow's run() calls its own)
    if getattr(m, "__dict__", {}).get("cloud_run") is real_run:
        m.cloud_run = run
try:
    rc = mod.main(args)
finally:
    with open(out, "w") as f:
        f.write(f"{round(sum(runs) * 1000) if runs else 'none'} {requests[0]}\n")
sys.exit(rc)
