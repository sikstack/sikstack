"""An in-process migration leaves the server's loggers on.

Several suites run ``alembic`` in-process (``command.upgrade``). ``alembic/env.py`` reads
``alembic.ini`` with ``fileConfig``, whose default disables every logger that already exists:
after one such test, a later test's ``caplog`` saw nothing from ``server.feedback.notify``.
Offline mode (``sql=True``) runs the same ``env.py`` without a database.
"""

from __future__ import annotations

import contextlib
import io
import logging
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_a_migration_run_in_process_leaves_existing_loggers_enabled(monkeypatch):
    from alembic import command
    from alembic.config import Config

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://nobody:none@127.0.0.1:1/none")
    logger = logging.getLogger("server.feedback.notify")
    monkeypatch.setattr(logger, "disabled", False)
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    sql = io.StringIO()
    try:
        with contextlib.redirect_stdout(sql):
            command.upgrade(Config(str(ROOT / "alembic.ini")), "0027_listen_voice:0028_design_notes", sql=True)
    finally:
        # fileConfig also replaces the root logger's handlers (pytest's capture among them).
        for h in root.handlers[:]:
            root.removeHandler(h)
        for h in handlers:
            root.addHandler(h)
        root.setLevel(level)
    assert "CREATE TABLE design_pins" in sql.getvalue()
    assert logger.disabled is False
