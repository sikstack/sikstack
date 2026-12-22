"""The migration rule: expand first, contract in a later deploy (deploy/README.md, "The migration rule").

A Production Deploy migrates the database, then rolls each service: for tens of seconds the old api
copy and the new one serve side by side on the new schema. So a revision may only *expand* the schema
(new tables, nullable columns or columns with a server default, new indexes). Anything the old code
would trip over is a *contract* step and belongs to a later deploy, once no running code reads or
writes what it removes:

- dropping a column or a table (``drop_column``, ``drop_table``, raw ``DROP COLUMN`` / ``DROP TABLE``);
- renaming a column or a table (``alter_column(new_column_name=...)``, ``rename_table``, raw ``RENAME``);
- adding a NOT NULL column without a server default (``add_column`` of a ``nullable=False`` column
  with no ``server_default``, raw ``ADD COLUMN ... NOT NULL`` without ``DEFAULT``): the old code's
  INSERTs do not name it and fail;
- making an existing column NOT NULL (``alter_column(nullable=False)``, raw ``SET NOT NULL``): the
  old code's INSERTs may leave it empty.

Only ``upgrade()`` is read; ``downgrade()`` undoes by design.

**The marker.** A contract step that is safe anyway (the table is new in the same revision, no
running code writes it, ...) names its exception on the line above the call or on one of its
lines::

    # migration-rule: <why the old code cannot trip over this>
    op.drop_column("projects", "legacy")

The reason must not be empty. The revisions that predate the rule are listed in ``GRANDFATHERED``
below with why each was safe; a new revision never goes there, it carries the marker.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

import pytest

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"

MARKER = re.compile(r"#\s*migration-rule:\s*(\S.*)$")

# Raw SQL inside op.execute(...) that contracts the schema.
_SQL_RULES = (
    (re.compile(r"\bDROP\s+(COLUMN|TABLE)\b", re.I), "raw DROP"),
    (re.compile(r"\bRENAME\b", re.I), "raw RENAME"),
    (re.compile(r"\bSET\s+NOT\s+NULL\b", re.I), "raw SET NOT NULL"),
)
_SQL_ADD = re.compile(r"\bADD\s+(COLUMN\s+)?[^,;]*", re.I)
_SQL_NOT_NULL = re.compile(r"\bNOT\s+NULL\b", re.I)
_SQL_DEFAULT = re.compile(r"\bDEFAULT\b", re.I)

# Revisions written before the rule, each read on 2026-12-03 (P111). Keyed by (file, finding);
# the value is why it is safe now. Both are applied in production already (alembic never runs a
# revision twice), and both shipped with a deploy that recreated the api rather than rolling it, so no
# old copy served beside the new schema.
GRANDFATHERED: dict[tuple[str, str], str] = {
    ("0003_org_level_credentials.py", "alter_column project_credentials.tenant_id nullable=False"): (
        "the column is added, backfilled from each credential's project and tightened in this one "
        "revision; the old code inserted credentials without tenant_id, so a key minted between the "
        "migration and the api's recreate would have failed (the documented mint window of its day). "
        "Applied in production in July 2026."
    ),
    ("0022_design_names_and_frames.py", "alter_column design_builds.name nullable=False"): (
        "the column is added, every existing build named, then tightened in this one revision; the old "
        "code's build INSERT did not name it, so a design publish between the migration and the "
        "recreate would have failed. Applied in production on 2026-12-03."
    ),
}


def _comments_by_line(source: str) -> dict[int, str]:
    out: dict[int, str] = {}
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            out[tok.start[0]] = tok.string
    return out


def _const(node: ast.AST | None):
    if isinstance(node, ast.Constant):
        return node.value
    return None


def _kw(call: ast.Call, name: str) -> ast.AST | None:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _strings(node: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _target(call: ast.Call) -> str:
    """`table.column` (or `table`) from an op call's leading string arguments, for messages."""
    names = [a.value for a in call.args[:2] if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    return ".".join(names) if names else "?"


def _column_is_strict(col: ast.AST) -> bool:
    """A `sa.Column(...)` with nullable=False and no server_default."""
    if not isinstance(col, ast.Call):
        return False
    return _const(_kw(col, "nullable")) is False and _kw(col, "server_default") is None


def _finding(call: ast.Call) -> str | None:
    func = call.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
    if name in ("drop_column", "drop_table", "rename_table"):
        return f"{name} {_target(call)}"
    if name == "alter_column":
        if _kw(call, "new_column_name") is not None:
            return f"alter_column {_target(call)} rename"
        nullable = _kw(call, "nullable")
        if nullable is not None:
            if _const(nullable) is False and _kw(call, "server_default") is None:
                return f"alter_column {_target(call)} nullable=False"
            if _const(nullable) is not True:
                return f"alter_column {_target(call)}"
        return None
    if name == "add_column":
        cols = list(call.args[1:2]) + [kw.value for kw in call.keywords if kw.arg == "column"]
        if any(_column_is_strict(c) for c in cols):
            return f"add_column {_target(call)} NOT NULL without server_default"
        return None
    if name == "execute":
        sql = " ".join(_strings(call))
        for rule, label in _SQL_RULES:
            if rule.search(sql):
                return label
        for m in _SQL_ADD.finditer(sql):
            clause = m.group(0)
            if _SQL_NOT_NULL.search(clause) and not _SQL_DEFAULT.search(clause):
                return "raw ADD COLUMN NOT NULL without DEFAULT"
    return None


def violations(path: Path, grandfathered: dict[tuple[str, str], str] | None = None) -> list[str]:
    """Each contract step in `path`'s upgrade() that names no exception."""
    grandfathered = GRANDFATHERED if grandfathered is None else grandfathered
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    comments = _comments_by_line(source)
    upgrade = next(
        (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "upgrade"), None
    )
    if upgrade is None:
        return []
    found: list[str] = []
    for node in ast.walk(upgrade):
        if not isinstance(node, ast.Call):
            continue
        finding = _finding(node)
        if finding is None:
            continue
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        marked = any(
            (m := MARKER.search(comments.get(line, ""))) and m.group(1).strip()
            for line in range(node.lineno - 1, end + 1)
        )
        if marked or (path.name, finding) in grandfathered:
            continue
        found.append(f"{path.name}:{node.lineno}: {finding}")
    return found


REVISIONS = sorted(VERSIONS.glob("[0-9]*.py"))


def test_there_are_revisions_to_read():
    assert REVISIONS, f"no revisions under {VERSIONS}"


@pytest.mark.parametrize("path", REVISIONS, ids=lambda p: p.name)
def test_every_revision_expands_or_names_its_exception(path: Path):
    found = violations(path)
    assert not found, (
        "a contract step without its exception (expand first, contract in a later deploy; "
        "deploy/README.md, 'The migration rule'). Move it to a later revision, or mark it "
        "'# migration-rule: <why it is safe>':\n  " + "\n  ".join(found)
    )


def test_every_grandfathered_entry_still_matches_a_finding():
    """A stale entry would silently allow a later, different step: each must still be found."""
    for (name, finding), why in GRANDFATHERED.items():
        assert why.strip()
        raw = violations(VERSIONS / name, grandfathered={})
        assert any(r.endswith(f": {finding}") for r in raw), (name, finding, raw)


# --- the checker itself, on fixture revisions ------------------------------------------------

_FIXTURE = '''
"""fixture revision"""
from alembic import op
import sqlalchemy as sa

revision = "9999"
down_revision = "0001"


def upgrade() -> None:
{body}


def downgrade() -> None:
    op.drop_column("t", "c")
'''


def _fixture(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "9999_fixture.py"
    path.write_text(_FIXTURE.format(body=body), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "body",
    [
        '    op.drop_column("projects", "legacy")',
        '    op.drop_table("old_things")',
        '    op.alter_column("projects", "name", new_column_name="title")',
        '    op.rename_table("projects", "spaces")',
        '    op.add_column("projects", sa.Column("kind", sa.Text(), nullable=False))',
        '    op.alter_column("projects", "kind", nullable=False)',
        '    op.execute("ALTER TABLE projects DROP COLUMN legacy")',
        '    op.execute(sa.text("ALTER TABLE projects RENAME COLUMN a TO b"))',
        '    op.execute("ALTER TABLE projects ADD COLUMN kind text NOT NULL")',
        '    with op.batch_alter_table("projects") as batch:\n        batch.drop_column("legacy")',
    ],
)
def test_a_contract_step_without_the_marker_fails(tmp_path: Path, body: str):
    assert violations(_fixture(tmp_path, body), grandfathered={})


@pytest.mark.parametrize(
    "body",
    [
        '    # migration-rule: no released code reads projects.legacy since 0040\n'
        '    op.drop_column("projects", "legacy")',
        '    op.drop_column(  # migration-rule: the table is created above in this revision\n'
        '        "projects", "legacy"\n    )',
    ],
)
def test_the_marker_names_the_exception(tmp_path: Path, body: str):
    assert violations(_fixture(tmp_path, body), grandfathered={}) == []


def test_an_empty_marker_is_no_exception(tmp_path: Path):
    body = '    # migration-rule:\n    op.drop_column("projects", "legacy")'
    assert violations(_fixture(tmp_path, body), grandfathered={})


@pytest.mark.parametrize(
    "body",
    [
        '    op.add_column("projects", sa.Column("kind", sa.Text(), nullable=True))',
        '    op.add_column("projects", sa.Column("kind", sa.Text(), nullable=False, server_default="a"))',
        '    op.create_table("t", sa.Column("id", sa.Integer(), nullable=False))',
        '    op.create_index("ix_t", "t", ["id"])',
        '    op.alter_column("projects", "kind", nullable=True)',
        '    op.execute("ALTER TABLE projects ADD COLUMN kind text NOT NULL DEFAULT \'a\'")',
        '    op.execute("UPDATE projects SET kind = \'a\'")',
    ],
)
def test_an_expansion_passes(tmp_path: Path, body: str):
    assert violations(_fixture(tmp_path, body), grandfathered={}) == []


def test_downgrade_is_not_read(tmp_path: Path):
    assert violations(_fixture(tmp_path, "    pass"), grandfathered={}) == []
