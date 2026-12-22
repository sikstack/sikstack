"""Test hygiene: never let an ambient Gemini key make the suite hit the network.

The embedding feature keys off GOOGLE_API_KEY / GEMINI_API_KEY (config.py). If the
developer's shell exports one (e.g. right after the P4.S6 live smoke), an unguarded
test would try a real embed. This autouse fixture strips those vars for every test;
a test that exercises embeddings opts back in explicitly AND monkeypatches
``embeddings.embed_texts`` with a fake — so no test ever calls the API.
"""
import os

import pytest
from argon2 import PasswordHasher


def pytest_xdist_auto_num_workers(config):
    """``-n auto`` (pyproject's addopts) picks the worker count. A run that names only
    test ids (``tests/test_x.py::test_y``) runs in one process, with plain output;
    ``PYTEST_XDIST_AUTO_NUM_WORKERS`` overrides the count, and ``-n 0`` (or ``-n N``)
    on the command line wins over all of this. The default is twice the cores, at most
    8: the gated tests mostly wait on Postgres round trips, not on a core."""
    if config.args and all("::" in arg for arg in config.args):
        return 0
    env = os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS")
    if env:
        return int(env)
    return min(8, 2 * (os.cpu_count() or 1))


_TEST_DB_VAR = "KB_TEST_DATABASE_URL"


def _worker_database(config) -> tuple[str, str | None] | None:
    """The one resolver of the test database, for every hook here: the variable its URL
    comes from, ``KB_TEST_DATABASE_URL`` only (an inherited ``DATABASE_URL`` is removed
    before any test, ``pytest_configure``), and under xdist this worker's own database's
    name: the URL's database plus the run's id (one per ``pytest`` invocation, shared by
    its workers) plus the worker's id, so no two workers, and no two runs on one Postgres,
    ever share one (None outside a worker). None when it is not set."""
    from urllib.parse import unquote, urlsplit

    var = _TEST_DB_VAR if os.environ.get(_TEST_DB_VAR) else None
    if var is None:
        return None
    workerinput = getattr(config, "workerinput", None)
    if workerinput is None:
        return var, None
    base = unquote(urlsplit(os.environ[var]).path.lstrip("/")) or "kb"
    return var, f"{base}_{workerinput['testrunuid'][:12]}_{workerinput['workerid']}"


def _admin_engine(url: str):
    from sqlalchemy import create_engine

    return create_engine(url, isolation_level="AUTOCOMMIT")


def pytest_configure(config):
    """Each xdist worker runs against a fresh database of its own on the test Postgres:
    many tests compare whole tables or count every row (a snapshot before and after a
    dry run, a storage ceiling over every attachment), which another worker's writes
    would change mid-test. Within a worker, tests run one at a time, as in a serial run.
    The worker's database replaces the URL in the variable it came from, so the modules
    read it as before; the run's scratch databases a test makes from this URL get their
    own names as before.

    First, an inherited ``DATABASE_URL`` (a developer's shell, a ``.env``) is removed:
    the server reads it as its tenant switch, so tests written for the default mode would
    fail against it, and a test would write to the database it names. The test database
    comes from ``KB_TEST_DATABASE_URL`` only; the controller removes it before xdist
    starts its workers, so they never see it, and the header says so."""
    if os.environ.pop("DATABASE_URL", None) is not None:
        config._kb_dropped_database_url = True
    found = _worker_database(config)
    if found is None or found[1] is None:
        return
    from sqlalchemy import make_url, text

    var, name = found
    shared = os.environ[var]
    engine = _admin_engine(shared)
    try:
        with engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as exc:
        if _unreachable(exc) is None:
            raise
        raise pytest.UsageError(f"{var} is set, but its Postgres cannot be reached: {exc}") from exc
    finally:
        engine.dispose()
    config._kb_shared_database = (var, shared)
    os.environ[var] = make_url(shared).set(database=name).render_as_string(hide_password=False)


def pytest_report_header(config):
    if getattr(config, "_kb_dropped_database_url", False):
        return (
            "DATABASE_URL: removed the inherited value for this run; the Postgres-gated "
            f"tests use {_TEST_DB_VAR} only"
            + ("" if os.environ.get(_TEST_DB_VAR) else " (not set: they skip)")
        )
    return None


def pytest_unconfigure(config):
    saved = getattr(config, "_kb_shared_database", None)
    if saved is None:
        return
    from sqlalchemy import make_url, text

    var, shared = saved
    name = make_url(os.environ[var]).database
    os.environ[var] = shared
    engine = _admin_engine(shared)
    try:
        with engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        engine.dispose()


def _unreachable(exc: BaseException | None) -> BaseException | None:
    """The connection error in ``exc``'s chain (cause or context), if any: refused,
    dropped, timed out, or a server that answers but refuses this URL."""
    import psycopg
    from sqlalchemy import exc as sa_exc

    kinds = (
        sa_exc.OperationalError,
        sa_exc.InterfaceError,
        psycopg.OperationalError,
        psycopg.InterfaceError,
        ConnectionError,
        TimeoutError,
    )
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, kinds):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """The Postgres-gated tests skip when no test database URL is set (``_worker_database``),
    as before. When one is set, a skip raised while handling a connection error (each gated
    fixture's ``except Exception: pytest.skip(...)``) is a failure: a run told to use
    Postgres never passes by skipping the tests that need it (CI sets the variable)."""
    report = yield
    found = _worker_database(item.config) if report.skipped else None
    if (
        found is not None
        and call.excinfo is not None
        and call.excinfo.errisinstance(pytest.skip.Exception)
    ):
        cause = _unreachable(call.excinfo.value.__cause__ or call.excinfo.value.__context__)
        if cause is not None:
            report.outcome = "failed"
            report.longrepr = (
                f"{found[0]} is set, but its Postgres cannot be reached, so this gated "
                f"test fails instead of skipping ({call.excinfo.value.msg}); "
                f"{type(cause).__name__}: {cause}"
            )
    return report


@pytest.fixture(scope="session", autouse=True)
def _cheap_password_hashes():
    """Every sign-up, sign-in and reset hashes or verifies a password; at argon2id's
    production cost (64 MiB, 3 passes, ~70 ms each) that was the largest share of the
    Postgres-gated suite. Tests swap in the cheapest argon2id parameters: the hash is
    still an argon2id string that ``verify_password`` checks the same way (a stored
    production-cost hash still verifies, since the parameters live in the hash)."""
    from server.accounts import security

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(security, "_password_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
        yield


@pytest.fixture(scope="session", autouse=True)
def _accounts_schema_once_per_database():
    """The Postgres-gated fixtures each call ``Base.metadata.create_all(engine,
    checkfirst=True)``: 45 existence probes per test against a database whose tables
    nothing in the suite drops. The first call for a database creates what is missing;
    a later ``checkfirst`` call on the same database (same URL) is skipped. A migration
    test's scratch database has its own name, so its first call still runs; a call with
    ``tables=`` or ``checkfirst=False`` always runs."""
    from server.persistence.base import Base

    real = Base.metadata.create_all
    done: set[str] = set()

    def create_all(bind, tables=None, checkfirst=True):
        if tables is not None or not checkfirst:
            return real(bind, tables=tables, checkfirst=checkfirst)
        key = bind.engine.url.render_as_string(hide_password=False)
        if key in done:
            return None
        real(bind, checkfirst=True)
        done.add(key)
        return None

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Base.metadata, "create_all", create_all)
        yield


@pytest.fixture(autouse=True)
def _no_ambient_gemini_key(monkeypatch):
    for var in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GEMINI_EMBEDDING_MODEL"):
        monkeypatch.delenv(var, raising=False)
    # Tests never trigger the boot reindex implicitly.
    monkeypatch.setenv("KB_STARTUP_REINDEX", "0")
    # Sign-up answers as it does by default (201 with a token) unless a test turns
    # the waitlist on itself, whatever the developer's shell exports.
    monkeypatch.delenv("KB_SIGNUP_WAITLIST", raising=False)


@pytest.fixture(scope="session", autouse=True)
def _kb_root_for_the_session(tmp_path_factory):
    """KB_ROOT defaults to the working directory (config.py), so code that runs while no
    test has set it (a module fixture's server, a thread a finished test left behind)
    would write ``tenants/`` and ``data/`` into the checkout: the session's baseline is
    a scratch root, restored after every test's own."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("KB_ROOT", str(tmp_path_factory.mktemp("kb-root-session")))
        yield


@pytest.fixture(autouse=True)
def _kb_root_outside_the_checkout(tmp_path_factory, monkeypatch):
    """Every test gets its own scratch KB_ROOT; a fixture or test that sets KB_ROOT
    itself runs after this autouse one and wins. KB_DB_PATH defaults under KB_ROOT,
    so it follows."""
    monkeypatch.setenv("KB_ROOT", str(tmp_path_factory.mktemp("kb-root")))
