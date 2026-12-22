"""What a reader of a production deploy's run can see (deploy/*.sh, .github/workflows/deploy-production.yml).

The run is public: its log, and the artifact folder it uploads. So the three deploy scripts run here for
real, as the runner runs them, with stand-ins for `ssh`, `scp` and `docker` (tests/fixtures/deploy_stubs)
that name the server, the login, the edge's network and the services' logs wherever the real ones would.
Whichever step fails, none of those may reach the log or the artifact folder; and the server keeps them.

The second half is what the server itself must have before a deploy: each missing piece stops it with one
line that names the piece, before anything is changed or built.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
STUBS = ROOT / "tests" / "fixtures" / "deploy_stubs"
ADDRESS, LOGIN, MARK, EDGE = "203.0.113.9", "boxlogin", "SERVICE-LOG member@private.example", "neighbours_network"
PRIVATE = (ADDRESS, LOGIN, "member@private.example", EDGE, "private-customer-file", "s3cret-token")
PUBLIC_ORIGIN = "https://github.example/public/repo.git"


def _bash_major() -> int:
    out = subprocess.run(["bash", "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True).stdout
    return int(out or 0)


# deploy.sh runs on a Linux server: it needs bash 4 (mapfile), GNU date and timeout. macOS has none.
on_linux = pytest.mark.skipif(
    _bash_major() < 4 or subprocess.run(["date", "-d", "@0"], capture_output=True).returncode != 0,
    reason="the rolling steps need bash 4 and GNU date",
)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


class Server:
    def __init__(self, tmp: Path, monkeypatch):
        self.tmp = tmp
        self.runner = tmp / "runner"
        shutil.copytree(ROOT / "deploy", self.runner / "deploy", ignore=shutil.ignore_patterns("*.pyc", "__pycache__"))
        self.box = tmp / "box"
        self.box_tmp = tmp / "box-tmp"
        self.box_tmp.mkdir()
        self.env = {
            **{k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR")},
            "PATH": f"{STUBS}:{os.environ['PATH']}",
            "GIT_CONFIG_GLOBAL": str(tmp / "gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "STUB_BOX_TMP": str(self.box_tmp),
            "STUB_STATE": str(tmp / "containers.json"),
            "STUB_CALLS": str(tmp / "calls.jsonl"),
            "STUB_EDGE_NETWORK": EDGE,
            "STUB_MARK": MARK,
            "HEALTH_TIMEOUT_S": "5",
            "HEALTH_POLL_S": "0",
            "EDGE_DNS_TTL_S": "0",
            "GITHUB_RUN_ID": "7",
            "ORACLE_SSH_HOST": ADDRESS,
            "ORACLE_SSH_USER": LOGIN,
            "ORACLE_REPO_PATH": str(self.box),
            "ORACLE_SSH_PRIVATE_KEY": "a key",
            "ORACLE_SSH_KNOWN_HOSTS": f"{ADDRESS} ssh-ed25519 AAAA",
        }
        public = tmp / "public"
        (tmp / "gitconfig").write_text(
            "[user]\n\tname = t\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n"
            f'[url "file://{public}"]\n\tinsteadOf = {PUBLIC_ORIGIN}\n'
        )
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", self.env["GIT_CONFIG_GLOBAL"])  # for git() here
        shutil.copytree(self.runner / "deploy", public / "deploy")
        (public / "compose.prod.yml").write_text("services: {}\n")
        (public / ".gitignore").write_text(".env\n")
        git(public, "init", "-q")
        self.move = commit(public, "the move")
        git(tmp, "clone", "-q", PUBLIC_ORIGIN, str(self.box))
        (public / "new.txt").write_text("new\n")
        self.tip = self.env["TARGET_SHA"] = commit(public, "after the move")
        (self.box / ".env").write_text(f'KB_API_TOKEN=s3cret-token\nEDGE_NETWORK="{EDGE}"\n')
        self.log = ""

    def deploy(self, **env: str) -> int:
        run = subprocess.run(
            ["bash", str(self.runner / "deploy" / "github-actions-production-deploy.sh")],
            env={**self.env, **env}, cwd=self.runner, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120,
        )
        self.log = run.stdout
        return run.returncode

    def published(self) -> str:
        """All a reader gets: the log and every file of the artifact folder."""
        folder = self.runner / "production-deploy-artifacts"
        files = [p for p in folder.rglob("*") if p.is_file()] if folder.exists() else []
        return "\n".join([self.log, *(f"{p.name}\n{p.read_text(errors='replace')}" for p in files)])

    def leaks(self) -> list[str]:
        text = self.published()
        return [f"{word!r}: {line}" for word in PRIVATE for line in text.splitlines() if word in line]

    def kept(self) -> dict[str, str]:
        """The records on the server: the folder the run's log names."""
        folder, = self.box_tmp.glob("knowledge-gha-artifacts-*")
        assert str(folder) in self.log
        return {p.name: p.read_text() for p in folder.iterdir()}

    def docker(self) -> list[list[str]]:
        calls = Path(self.env["STUB_CALLS"])
        return [json.loads(x) for x in calls.read_text().splitlines()] if calls.exists() else []

    def head(self) -> str:
        return git(self.box, "rev-parse", "HEAD")


@pytest.fixture()
def server(tmp_path, monkeypatch):
    return Server(tmp_path, monkeypatch)


# --- nothing private is shown, whichever step fails --------------------------------------------------


@pytest.mark.parametrize(("how", "said"), [
    ("refused", "the server did not answer"),
    ("denied", "the login was refused"),
    ("hostkey", "host key is not the pinned one"),
    ("scp", "could not copy the deploy scripts"),
    ("cut", "the connection was cut"),
])
def test_a_connection_that_fails_says_why_without_naming_the_server(server, how, said):
    assert server.deploy(STUB_SSH=how) != 0
    assert server.leaks() == []
    assert said in server.log
    assert server.docker() == []


def test_a_hand_edited_checkout_is_refused_without_its_file_names(server):
    (server.box / "new-private-customer-file").write_text("x")
    (server.box / "compose.prod.yml").write_text("edited\n")
    assert server.deploy() != 0
    assert "dirty tracked worktree" in server.log
    assert server.leaks() == []
    assert "private-customer-file" in server.kept()["deploy-output.txt"]


@pytest.mark.parametrize(("step", "said"), [
    ("build", "docker compose build FAILED"),
    pytest.param("migrate", "alembic upgrade head FAILED", marks=on_linux),
    pytest.param("gate", "the new copy failed its health check", marks=on_linux),
])
def test_a_step_that_fails_keeps_its_output_and_the_service_logs_on_the_server(server, step, said):
    assert server.deploy(STUB_FAIL=step) != 0
    assert said in server.log
    assert server.leaks() == []
    kept = server.kept()
    assert MARK in kept["deploy-output.txt"]
    if step == "gate":
        assert {"deploy-api-logs.txt", "deploy-web-logs.txt", "deploy-knowledge-web-new-copy-logs.txt"} <= set(kept)
        assert MARK in kept["deploy-knowledge-web-new-copy-logs.txt"]


@on_linux
def test_a_deploy_that_succeeds_shows_its_steps_and_nothing_private(server):
    assert server.deploy() == 0, server.log
    assert server.leaks() == []
    assert server.head() == server.tip
    assert server.log.count("is the one copy serving") == 4
    assert "new copy held off the edge's network" in server.log
    assert "[deploy] DONE" in server.log
    artifact = [p.name for p in (server.runner / "production-deploy-artifacts").iterdir()]
    assert artifact == ["deploy-steps.log"]
    assert MARK in server.kept()["deploy-output.txt"]


def test_a_deploy_removes_the_kept_folders_of_14_days_and_says_so(server):
    def folder(name: str, days: float) -> Path:
        path = server.box_tmp / name
        path.mkdir()
        (path / "deploy-output.txt").write_text(MARK)
        os.utime(path, (time.time() - days * 86400,) * 2)
        return path

    hand, run = folder("knowledge-gha-artifacts", 14.5), folder("knowledge-gha-artifacts-1-1-aaaa", 14.5)
    recent, other = folder("knowledge-gha-artifacts-2-1-aaaa", 12.5), folder("knowledge-other", 99)
    server.deploy(STUB_FAIL="build")
    assert (hand.exists(), run.exists(), recent.exists(), other.exists()) == (False, False, True, True)
    assert "(kept 14 days, then removed by the next deploy)" in server.log


@pytest.mark.parametrize(("name", "said"), [
    ("knowledge-gha-artifacts", "(kept 14 days, then removed by the next deploy)"),
    ("my-records", "(kept until you remove it)"),
])
def test_a_hand_run_says_what_happens_to_its_folder(server, name, said):
    """On the server itself, no runner: a folder named again after 14 days starts empty."""
    folder = server.box_tmp / name
    folder.mkdir()
    (folder / "old.txt").write_text(MARK)
    os.utime(folder, (time.time() - 30 * 86400,) * 2)
    run = subprocess.run(
        ["bash", str(server.box / "deploy" / "oracle-production-deploy-remote.sh")], capture_output=True, text=True,
        env={**server.env, "REPO_PATH": str(server.box), "REMOTE_ARTIFACT_DIR": str(folder), "STUB_FAIL": "build"},
    )
    assert f"in {folder} {said}" in run.stdout, run.stderr
    assert (folder / "deploy-output.txt").exists()
    assert (folder / "old.txt").exists() == (name == "my-records")


def test_the_workflow_takes_the_address_and_the_login_from_secrets():
    text = (ROOT / ".github/workflows/deploy-production.yml").read_text()
    job = yaml.safe_load(text)["jobs"]["deploy"]
    assert job["environment"]["name"] == "production"
    env = next(s["env"] for s in job["steps"] if s.get("id") == "deploy")
    for name in ("HOST", "USER", "PRIVATE_KEY", "KNOWN_HOSTS"):
        assert env[f"ORACLE_SSH_{name}"] == f"${{{{ secrets.ORACLE_SSH_{name} }}}}"


# --- a missing piece stops the deploy before anything is changed -------------------------------------


@pytest.mark.parametrize("name", ["ORACLE_SSH_HOST", "ORACLE_SSH_USER", "ORACLE_SSH_PRIVATE_KEY", "ORACLE_SSH_KNOWN_HOSTS"])
def test_a_missing_secret_is_named(server, name):
    assert server.deploy(**{name: ""}) != 0
    assert f"required setting is missing: {name}" in server.log
    assert server.leaks() == []


def assert_nothing_changed(server, head: str):
    assert server.head() == head
    assert not [c for c in server.docker() if c[:1] == ["compose"] and c[3:4] in (["build"], ["up"])]
    assert server.leaks() == []


def test_the_edge_network_must_exist(server):
    (server.box / ".env").write_text("KB_API_TOKEN=s3cret-token\nEDGE_NETWORK=s3cret-token\n")
    head = server.head()
    assert server.deploy() != 0
    assert "names no Docker network of this box" in server.log
    assert not [c for c in server.docker() if "run" in c], "not even the reconcile ran"
    assert_nothing_changed(server, head)


# A .env, and the network Compose reads from it.
ENV_FORMS = [
    (f"EDGE_NETWORK={EDGE}\n", EDGE),
    (f"export EDGE_NETWORK={EDGE}\n", EDGE),
    (f"EDGE_NETWORK = {EDGE}\n", EDGE),
    (f"  EDGE_NETWORK={EDGE}\n", EDGE),
    (f"EDGE_NETWORK={EDGE} # the edge\n", EDGE),
    (f"EDGE_NETWORK='{EDGE}'\n", EDGE),
    (f'EDGE_NETWORK="{EDGE}" # the edge\n', EDGE),
    (f"EDGE_NETWORK={EDGE}\r\n", EDGE),
    (f"EDGE_NETWORK=older\nEDGE_NETWORK={EDGE}\n", EDGE),
    ("", ""),
    ("EDGE_NETWORK=\n", ""),
    ("# EDGE_NETWORK=older\n", ""),
    ('EDGE_NETWORK="s3cret-token\n', None),  # Compose cannot read the file
]


@pytest.mark.parametrize(("text", "value"), ENV_FORMS)
def test_the_deploy_takes_every_form_of_the_line_compose_takes(server, text, value):
    (server.box / ".env").write_bytes(b"KB_API_TOKEN=s3cret-token\n" + text.encode())
    head = server.head()
    assert server.deploy(STUB_FAIL="build") != 0
    if value:
        assert "docker compose build FAILED" in server.log, server.log
        assert server.leaks() == []
    else:
        assert ("EDGE_NETWORK is missing from" if value == "" else "Docker Compose cannot read") in server.log
        assert not [c for c in server.docker() if "run" in c], "not even the reconcile ran"
        assert_nothing_changed(server, head)


def test_the_callers_edge_network_wins(server):
    (server.box / ".env").write_text("EDGE_NETWORK=s3cret-token\n")
    server.deploy(STUB_FAIL="build", EDGE_NETWORK=EDGE)
    assert "docker compose build FAILED" in server.log, server.log


@pytest.mark.skipif(
    not shutil.which("docker") or subprocess.run(["docker", "compose", "version"], capture_output=True).returncode != 0,
    reason="needs the real docker compose (it reads files only: no daemon)",
)
def test_the_real_compose_reads_each_form_as_the_stub_and_the_compose_file_do(tmp_path):
    line = next(x for x in (ROOT / "deploy/deploy.sh").read_text().splitlines() if x.startswith("edge_network="))
    shutil.copy(ROOT / "compose.prod.yml", tmp_path)
    env = {k: v for k, v in os.environ.items() if k != "EDGE_NETWORK" and not k.startswith("COMPOSE_")}
    script = f'set -euo pipefail; ENV_FILE=.env APP_DIR=. COMPOSE_FILE=x; die() {{ exit 9; }}\n{line}\nprintf %s "$edge_network"'
    for text, value in ENV_FORMS:
        (tmp_path / ".env").write_bytes(text.encode())
        ours = subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
        assert (ours.returncode, ours.stdout, ours.stderr) == ((9, "", "") if value is None else (0, value, "")), text
        whole = subprocess.run(["docker", "compose", "-f", "compose.prod.yml", "config"],
                               cwd=tmp_path, env=env, capture_output=True, text=True)
        assert (yaml.safe_load(whole.stdout)["networks"]["edge"]["name"] if whole.returncode == 0 else "") == (value or ""), text


def test_an_ssh_origin_is_refused_without_printing_it(server):
    git(server.box, "remote", "set-url", "origin", f"git@{EDGE}:private/repo.git")
    head = server.head()
    assert server.deploy() != 0
    assert "'origin' is not an https address" in server.log
    assert_nothing_changed(server, head)


def replace_history(server) -> str:
    """The server still on the repository this one replaced: a history with no commit in common."""
    git(server.box, "checkout", "-q", "--orphan", "old")
    old = commit(server.box, "the old repository")
    git(server.box, "branch", "-q", "-M", "old", "main")
    return old


def test_a_replaced_history_is_refused_until_it_is_joined(server):
    old = replace_history(server)
    assert server.deploy() != 0
    assert "shares no history with origin/main" in server.log
    assert_nothing_changed(server, old)


@on_linux
def test_a_joined_history_fast_forwards(server):
    old = replace_history(server)
    git(server.box, "fetch", "-q", "origin", "main")
    git(server.box, "replace", "--graft", server.move, old)
    assert server.deploy() == 0, server.log
    assert "fast-forward (ff-only)" in server.log
    assert server.head() == server.tip
    git(server.box, "replace", "-d", server.move)
    assert git(server.box, "status", "--porcelain") == ""
