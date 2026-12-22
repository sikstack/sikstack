# The sikstack plugin's engine lints, over code no smoke run reaches whole: the engine stamp's guard over every raw
# workspace write, the order of a stale refusal (branch-strict), and the Migration notes parser over the whole
# changelog. The guard lint and the notes parser stayed because their mutants went green against every other test; the
# walker holds every cloud command's order, where a behaviour test holds only one. A pin a behaviour
# test holds was cut, as were the retired-terms lint and every wording pin.
# Not a script of its own: tests/smoke.sh's Test 0 runs it after tests/static_pins.py, one top-level statement at a
# time, in that file's namespace (root, LIVE, re and _ast are its names).

# The engine stamp's guard (works/engine.json): a process older than the stamp writes nothing, so every raw write to the
# workspace sits in a function that crosses the guard (engine_mutation or engine_write, in wf_stamp) or is named below
# with why it may skip it. A raw write: shutil's move, rmtree and copies; os.replace, rename, remove, unlink, rmdir; a
# path's unlink, rmdir, write_text, write_bytes, touch; open/fdopen for writing. A git runner that takes its subcommand
# from a variable is a known one (the workspace's own repo goes through wf_gitio._git, which guards its mutations), and a
# literal git mutation outside _git is allowed only where no workspace exists yet.
_ENGINE_GUARD_FREE_MODULES = {"wf_init.py", "wf_migrate.py", "wf_setup.py", "wf_shared.py", "wf_library.py", "wf_library_core.py"}  # before a workspace exists, or none at all (wf_shared: ~/.local only)
_ENGINE_GUARD_ALLOW = {
    "wf_stamp.py:_write_text_raw",  # write_text's body, behind engine_write
    "wf_cloud.py:_cloud_write_bytes", "wf_cloud.py:_cloud_remove",  # sikstack's truth landing in a pull (judged after it)
    "wf_cloud_session.py:clear_journal", "wf_cloud_push.py:_push",  # CLOUD_DIR, the link's local bookkeeping
    # CLOUD_DIR again, in commands whose stale refusal must come first: each is also in _ENGINE_FIRST below, which pins
    # the verdict before its first effect, so this entry never hides the order.
    "wf_cloud_link.py:cloud_link_with", "wf_cloud_unlink.py:cloud_unlink", "wf_cloud_unlink.py:cloud_unlink_from_disk",
    "wf_cloud_inbox.py:remove",  # the inbox applier's undo of a crashed entry: the tree put back as the entry found it
    "wf_cloud_link.py:cloud_save_key", "wf_net.py:cloud_device_sign_in",  # the user's key file and sign-in's data dir
    "wf_cold.py:keep", "wf_cold.py:_materialize", "wf_cold.py:cmd_cold_clear",  # .sikstack/cache/, the cold reads' cache
    "wf_worktree_nested.py:_parallel_start_nested",  # copies the host's CLAUDE.local.md into the host worktree (outside the workspace)
    "wf_design.py:design_publish",  # packs the build into a temporary file (outside the workspace)
    "wf_retire.py:_branch_copy",  # the phase branch's record, read into a temporary folder (outside the workspace)
    "wf_library_verbs.py:cmd_render",  # the render page and its frame list, in a temporary folder (no workspace)
    "adapter_writer.py:writer_run_agy",  # the writer's own temporary folder, agy's cwd, removed after (no workspace)
    "wf_release.py:merge_file",  # git merge-file's three inputs, in a temporary folder (no workspace)
    "wf_mirror.py:_write_copy",  # mirror's copy, in a folder outside the workspace and its host (_target refuses one inside)
    # the recipes a skill names (adapter_recipes.py): byte copies an agent made with cp and mv before, and a product
    # repo's own files; no workspace state the engine writes
    "adapter_recipes.py:cmd_keep_read", "adapter_recipes.py:cmd_contract_patch",
}
_ENGINE_GIT_RUNNERS = {  # subprocess git with a variable subcommand
    "wf_gitio.py:_git",  # the workspace's runner: its mutations cross engine_mutation
    "wf_agenda_links.py:_git_lines_in", "wf_pr_check.py:_pr_generated_paths",  # cat-file and check-attr queries
    "wf_repos.py:_repo_git", "wf_design.py:_design_git",  # a product repo's reads (registry checks, design-sign)
    "wf_release.py:_release_git",  # a product repo's release reads (show, ls-tree, merge-base, diff), and the landing's roll objects
    "wf_diffkind.py:_git_read",  # phase scope's words-or-code reads (rev-list, diff --raw, cat-file; ls-tree, grep, rev-parse for test titles)
    "wf_pr_carve.py:_plumb",  # the carve's objects: read-tree, update-index, write-tree on a temporary index, commit-tree
    "adapter_recipes.py:_git",  # contract-patch's product repo: the slice's own paths (status, ls-files, ls-tree, diff-index, a scratch index's add, read-tree and apply; reset and checkout-index to restore)
}
_ENGINE_GIT_MUTATING = {"add", "am", "apply", "checkout", "cherry-pick", "clean", "commit", "gc", "init", "merge", "mv", "notes",
                        "pull", "rebase", "reset", "restore", "revert", "rm", "stash", "switch", "tag", "update-ref", "worktree", "branch"}
def _engine_mode(_args, _keywords):  # an open mode that writes (w, a, x or +)
    _modes = [a for a in _args if isinstance(a, _ast.Constant)] + [k.value for k in _keywords if k.arg == "mode"]
    return any(isinstance(m, _ast.Constant) and isinstance(m.value, str) and set(m.value) & set("wax+") for m in _modes)
def _engine_raw_kind(_call):
    _f = _call.func
    if isinstance(_f, _ast.Attribute):
        _recv = _f.value.id if isinstance(_f.value, _ast.Name) else None
        if _recv == "shutil" and _f.attr in ("move", "rmtree", "copy", "copy2", "copyfile", "copytree"):
            return f"shutil.{_f.attr}"
        if _recv == "os" and _f.attr in ("replace", "rename", "remove", "unlink", "rmdir", "removedirs"):
            return f"os.{_f.attr}"
        if _recv == "os" and _f.attr == "fdopen":
            return "os.fdopen" if _engine_mode(_call.args[1:2], _call.keywords) else None
        if _recv != "os" and _f.attr in ("unlink", "rmdir", "write_text", "write_bytes", "touch"):
            return f".{_f.attr}"
        if _f.attr == "open" and _recv != "os" and _engine_mode(_call.args[:1], _call.keywords):
            return ".open"
    if isinstance(_f, _ast.Name) and _f.id == "open" and _engine_mode(_call.args[1:2], _call.keywords):
        return "open"
    return None
def _engine_git_kind(_call):
    _f = _call.func
    if not (isinstance(_f, _ast.Attribute) and _f.attr == "run" and isinstance(_f.value, _ast.Name) and _f.value.id == "subprocess"):
        return None
    _argv = _call.args[0] if _call.args else None
    if not (isinstance(_argv, _ast.List) and _argv.elts and isinstance(_argv.elts[0], _ast.Constant) and _argv.elts[0].value == "git"):
        return None
    _rest = list(_argv.elts[1:])
    while _rest and isinstance(_rest[0], _ast.Constant) and str(_rest[0].value).startswith("-"):  # -C <dir>, --no-optional-locks
        _rest = _rest[2:] if _rest[0].value == "-C" else _rest[1:]
    if not _rest or not isinstance(_rest[0], _ast.Constant):
        return "runner"
    return "mutation" if _rest[0].value in _ENGINE_GIT_MUTATING else None
_engine_bad, _engine_seen = [], set()
def _engine_visit(_name, _src, _node, _fn):
    for _child in _ast.iter_child_nodes(_node):
        _inner = _child if isinstance(_child, (_ast.FunctionDef, _ast.AsyncFunctionDef)) else _fn
        if isinstance(_child, _ast.Call):
            _key = f"{_name}:{_fn.name if _fn is not None else '<module>'}"
            _raw, _git_kind = _engine_raw_kind(_child), _engine_git_kind(_child)
            if _raw and _name not in _ENGINE_GUARD_FREE_MODULES:
                _lines = _src.splitlines()[_fn.lineno - 1:_fn.end_lineno] if _fn is not None else []
                _body = "\n".join(_lines)
                if _key in _ENGINE_GUARD_ALLOW:
                    _engine_seen.add(_key)
                elif "engine_mutation(" not in _body and "engine_write(" not in _body:
                    _engine_bad.append(f"{_key}:{_child.lineno} {_raw} writes outside the engine stamp's guard")
            if _git_kind == "runner":
                if _key in _ENGINE_GIT_RUNNERS:
                    _engine_seen.add(_key)
                elif _name not in _ENGINE_GUARD_FREE_MODULES:
                    _engine_bad.append(f"{_key}:{_child.lineno} runs git with a variable subcommand outside the known runners")
            if _git_kind == "mutation" and _name not in _ENGINE_GUARD_FREE_MODULES:
                _engine_bad.append(f"{_key}:{_child.lineno} runs a git mutation outside wf_gitio._git")
        _engine_visit(_name, _src, _child, _inner)
for _f in sorted((root / "scripts").glob("*.py")) + sorted((root / "adapters/claude_code").glob("*.py")):
    _src = _f.read_text(encoding="utf-8")
    _engine_visit(_f.name, _src, _ast.parse(_src), None)
assert not _engine_bad, _engine_bad
assert not (_ENGINE_GUARD_ALLOW | _ENGINE_GIT_RUNNERS) - _engine_seen, sorted((_ENGINE_GUARD_ALLOW | _ENGINE_GIT_RUNNERS) - _engine_seen)
_store = (root / "scripts/wf_stamp.py").read_text(encoding="utf-8")
# The order of a stale refusal: in a stale process it comes before any of the command's effects. Each function below has
# effects past the workspace's guarded writers (a request that changes sikstack, CLOUD_DIR, the [cloud] or [design]
# table, the key file, a sign-in, the inbox's answers), so every one of its effect calls (_ENGINE_EFFECTS) must be gated
# by a check that blocks a stale process, never by a verdict whose answer is ignored. An effect is gated when, walking
# the function's statements in source order, a stop came since the last pull or held-stamp judgement (begin, _pull,
# engine_judge_held, engine_judge_join: each may make the process stale, so the verdict must be taken again after it), or when it sits in the
# branch an `if` on the verdict's `stale` takes for a process that is not stale. A stop is engine_refuse_stale() as a
# statement, or an `if` on the verdict's `stale` (engine_verdict()["stale"], or a name assigned from it since the last
# pull) whose stale branch ends in a return, a raise or engine_refuse_stale(). A bare engine_verdict() gates nothing.
# CloudSession.commit is on the list, so a call to it needs no verdict of its own.
_ENGINE_STOP = "engine_refuse_stale"
_ENGINE_RESETS = {"begin", "_pull", "engine_judge_held", "engine_judge_join"}
_ENGINE_EFFECTS = {"send", "_push", "evict", "settle_appends", "cloud_restore_cold", "rmtree", "cloud_drop_link",
                   "cloud_write_link", "config_write_table", "cloud_save_key", "cloud_exclude", "write_back", "keep_held",
                   "cloud_inbox_apply", "cloud_keep", "cloud_device_sign_in", "cloud_link_with", "_link_drop_design",
                   "_cloud_remove", "_git", "mkdir"}
_ENGINE_FIRST = {  # file:function -> effect calls allowed before the verdict, each with why
    "wf_cloud_link.py:cloud_link": {}, "wf_cloud_link.py:cloud_link_with": {}, "wf_cloud_link.py:cloud_rekey_with": {},
    "wf_cloud_unlink.py:cloud_unlink": {}, "wf_cloud_unlink.py:cloud_unlink_from_disk": {}, "wf_cloud_push.py:commit": {},
    "wf_cloud_inbox.py:cloud_inbox_step": {}, "wf_cloud_checkout.py:cloud_phase_join": {},
    "wf_cloud_sync.py:cloud_sync_run": {"_push": "the resend of a journaled batch: an earlier command's push, as it composed it",
                                        "cloud_keep": "the paired `if keep:` blocks: the first one's stop gates the second (nothing between them changes keep)"},
}
def _engine_name(_call):
    _f = _call.func
    return _f.attr if isinstance(_f, _ast.Attribute) else getattr(_f, "id", "")
def _engine_stale_test(_test, _names):  # True: stale when the test holds; False: stale when it fails; None: no stale test
    if isinstance(_test, _ast.UnaryOp) and isinstance(_test.op, _ast.Not):
        _inner = _engine_stale_test(_test.operand, _names)
        return None if _inner is None else not _inner
    _sub = getattr(_test, "slice", None)
    _sub = _sub.value if type(_sub).__name__ == "Index" else _sub  # Python 3.8 wraps a subscript's key in Index
    if isinstance(_test, _ast.Subscript) and isinstance(_test.value, _ast.Call) and _engine_name(_test.value) == "engine_verdict" \
            and isinstance(_sub, _ast.Constant) and _sub.value == "stale":
        return True
    if isinstance(_test, _ast.Name) and _test.id in _names:
        return True
    return None
def _engine_ends(_block):  # a stale process never falls out of this branch
    _last = _block[-1] if _block else None
    return isinstance(_last, (_ast.Return, _ast.Raise)) or (isinstance(_last, _ast.Expr) and isinstance(_last.value, _ast.Call)
                                                            and _engine_name(_last.value) == _ENGINE_STOP)
class _EngineOrder:
    def __init__(self, key, allowed):
        self.key, self.allowed, self.gated, self.names, self.effects, self.bad = key, allowed, False, set(), 0, []
    def scan(self, node, stop=None):  # the calls in one statement's own expressions, in source order
        _calls = sorted((c for c in _ast.walk(node) if isinstance(c, _ast.Call)), key=lambda c: (c.lineno, c.col_offset))
        for _c in _calls:
            _n = _engine_name(_c)
            if _n in _ENGINE_RESETS:
                self.gated = False
                self.names.clear()
            elif _c is stop:
                self.gated = True
            elif _n in _ENGINE_EFFECTS:
                self.effects += 1
                if not self.gated and _n not in self.allowed:
                    self.bad.append(f"{self.key}:{_c.lineno} {_n} runs with no stale check blocking it (a stop since the last pull, or the not-stale branch of an if on the verdict)")
    def walk(self, stmts):  # branch-strict: a stop on one path gates only that path
        for _s in stmts:
            if isinstance(_s, _ast.If):
                _pol = _engine_stale_test(_s.test, self.names)
                self.scan(_s.test)
                if _pol is None:  # either branch may run: gated after only when every path that falls out is
                    _before = self.gated
                    self.walk(_s.body)
                    _body = None if _engine_ends(_s.body) else self.gated
                    self.gated = _before
                    self.walk(_s.orelse)
                    _else = None if _engine_ends(_s.orelse) else self.gated
                    _out = [g for g in (_body, _else) if g is not None]
                    self.gated = all(_out) if _out else True
                    continue
                _stale, _live = (_s.body, _s.orelse) if _pol else (_s.orelse, _s.body)
                self.walk(_stale)
                _after_stale = self.gated
                self.gated = True
                self.walk(_live)
                self.gated = self.gated if _engine_ends(_stale) else (self.gated and _after_stale)
            elif isinstance(_s, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                _before = self.gated
                self.walk(_s.body)  # a nested callback, run after the statements before it; its stop gates only itself
                self.gated = _before
            elif isinstance(_s, (_ast.For, _ast.AsyncFor, _ast.While)):
                self.scan(_s.iter if hasattr(_s, "iter") else _s.test)
                _before = self.gated
                self.walk(_s.body)  # the body may run no time: its stop gates only its own later statements
                self.gated = _before
                self.walk(_s.orelse)
            elif isinstance(_s, (_ast.With, _ast.AsyncWith)):
                for _item in _s.items:
                    self.scan(_item.context_expr)
                self.walk(_s.body)
            elif isinstance(_s, _ast.Try):  # a handler runs from any point of the body, so from the state before it
                _before = self.gated
                self.walk(_s.body)
                self.walk(_s.orelse)
                _outs = [] if _engine_ends(_s.orelse or _s.body) else [self.gated]
                for _h in _s.handlers:
                    self.gated = _before
                    self.walk(_h.body)
                    _outs += [] if _engine_ends(_h.body) else [self.gated]
                self.gated = all(_outs) if _outs else True
                self.walk(_s.finalbody)
            else:
                _stop = _s.value if isinstance(_s, _ast.Expr) and isinstance(_s.value, _ast.Call) \
                    and _engine_name(_s.value) == _ENGINE_STOP else None
                self.scan(_s, _stop)
                if isinstance(_s, (_ast.Assign, _ast.AnnAssign, _ast.AugAssign)):
                    _targets = _s.targets if isinstance(_s, _ast.Assign) else [_s.target]
                    _ids = {n.id for t in _targets for n in _ast.walk(t) if isinstance(n, _ast.Name)}
                    self.names -= _ids
                    if isinstance(_s, _ast.Assign) and _s.value is not None and _engine_stale_test(_s.value, self.names) is True \
                            and all(isinstance(t, _ast.Name) for t in _targets):
                        self.names |= _ids
_order_bad = []
for _key, _allowed in sorted(_ENGINE_FIRST.items()):
    _file, _fname = _key.split(":")
    _defs = [n for n in _ast.walk(_ast.parse((root / "scripts" / _file).read_text(encoding="utf-8")))
             if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and n.name == _fname]
    if len(_defs) != 1:
        _order_bad.append(f"{_key}: {len(_defs)} definitions")
        continue
    _walker = _EngineOrder(_key, _allowed)
    _walker.walk(_defs[0].body)
    _order_bad += _walker.bad
    if not _walker.effects:
        _order_bad.append(f"{_key}: no effect call left to order (update _ENGINE_FIRST)")
assert not _order_bad, _order_bad
# The walker's own teeth: a verdict whose answer is ignored, or a stop taken before a pull or a held-stamp judgement,
# leaves the effect ungated; a stop, a stale branch that returns, or the not-stale branch gates it.
for _snippet, _gated in (("engine_verdict()\ns.send(x)", False), ("engine_refuse_stale()\ns.begin()\ns.send(x)", False),
                         ("engine_refuse_stale()\nengine_judge_held(d, w)\ns.send(x)", False),
                         ("x = engine_refuse_stale()\ns.send(x)", False), ("if engine_verdict()['stale']:\n    s.clear()\ns.send(x)", False),
                         ("stale = engine_verdict()['stale']\ns.begin()\nif stale:\n    return 0\ns.send(x)", False),
                         ("engine_refuse_stale()\ns.send(x)", True), ("if engine_verdict()['stale']:\n    return 0\ns.send(x)", True),
                         ("s.begin()\nstale = engine_verdict()['stale']\nif stale:\n    s.clear()\nelse:\n    s.send(x)", True),
                         ("if not engine_verdict()['stale']:\n    s.send(x)", True),
                         ("s.begin()\nstale = engine_verdict()['stale']\nif stale:\n    engine_refuse_stale()\nshutil.rmtree(p)", True),
                         # branch-strict: a stop under a condition, in a loop, a handler or an uncalled def
                         # gates only its own path; one on every path that falls out gates what follows
                         ("if x:\n    engine_refuse_stale()\ns.send(x)", False), ("for i in y:\n    engine_refuse_stale()\ns.send(x)", False),
                         ("try:\n    f()\nexcept E:\n    engine_refuse_stale()\ns.send(x)", False),
                         ("def g():\n    engine_refuse_stale()\ns.send(x)", False),
                         ("if x:\n    engine_refuse_stale()\nelse:\n    engine_refuse_stale()\ns.send(x)", True),
                         ("if x:\n    return 0\nengine_refuse_stale()\ns.send(x)", True),
                         ("if x:\n    return 0\nelse:\n    engine_refuse_stale()\ns.send(x)", True),
                         ("try:\n    engine_refuse_stale()\nexcept E:\n    return 1\ns.send(x)", True)):
    _walker = _EngineOrder("selftest", {})
    _walker.walk(_ast.parse("def f():\n" + "".join(f"    {_l}\n" for _l in _snippet.splitlines())).body[0].body)
    assert _walker.effects and (not _walker.bad) == _gated, (_snippet, _walker.bad)
assert {"wf_cloud_link.py:cloud_link_with", "wf_cloud_unlink.py:cloud_unlink",
        "wf_cloud_unlink.py:cloud_unlink_from_disk"} <= set(_ENGINE_FIRST)
# The stamp alone judges an engine: where it runs from (a row of Claude Code's installed_plugins.json, a branch, another
# harness's bundle) never counts, and no variable lifts the rule. Neither the old override's name nor the origin rule's
# names are left in the plugin or the repository's scripts/ (the Antigravity builder's input), past the changelog's
# history. The variable's name is spelled in halves so this file never holds it.
_raise_var = ("SIKSTACK_ENGINE_" + "RAISE").encode()
_origin_re = re.compile(rb"\b(installed_engine_roots|engine_origin|ENGINE_ORIGIN_\w+|_engine_origin_parts|ENGINE_RAISE_ENV|"
                        rb"engine_judge_linking)\b")
_origin_bad = []
for _top in (root, root.parents[1] / "scripts"):
    for _f in sorted(_top.rglob("*")) if _top.is_dir() else ():
        _rel = _f.relative_to(_top).parts
        if not _f.is_file() or "__pycache__" in _rel or _rel[0] in ("changelog", ".git") or _rel == ("CHANGELOG.md",):
            continue
        _b = _f.read_bytes()
        if _raise_var in _b:
            _origin_bad.append(f"{_f}: names the retired override variable")
        if _f.name != "static_pins_engine.py" and _origin_re.search(_b):
            _origin_bad.append(f"{_f}: names {_origin_re.search(_b).group(1).decode()}, the retired origin rule")
assert not _origin_bad, _origin_bad
# The Migration notes reach the agent in every form the CHANGELOG writes them: a list item (its wrapped lines indented)
# or a paragraph of its own (to the next blank line), as 0.11.0's is. The engine's own parser, run over the whole
# CHANGELOG (CHANGELOG.md and its archive changelog/, read by the engine's one reader, changelog_text), reads each
# release's first note whole.
_notes_ns = {"re": re}
exec(compile(_ast.Module(body=[_n for _n in _ast.parse(_store).body
                               if (isinstance(_n, _ast.Assign) and [getattr(_t, "id", "") for _t in _n.targets] in (["ENGINE_CHANGELOG_RE"], ["ENGINE_NOTE_RE"]))
                               or (isinstance(_n, _ast.FunctionDef) and _n.name in ("_changelog_notes", "changelog_text"))], type_ignores=[]),
             "wf_stamp.py", "exec"), _notes_ns)
assert {"ENGINE_CHANGELOG_RE", "ENGINE_NOTE_RE", "_changelog_notes", "changelog_text"} <= set(_notes_ns), sorted(_notes_ns)
_log = _notes_ns["changelog_text"](root)
_read = _notes_ns["_changelog_notes"](_log)
_mark = re.compile(r"^(- )?\*\*Migration notes(?::\*\*|\.\*\*|\*\*[:.])\s*")
_heads = list(_notes_ns["ENGINE_CHANGELOG_RE"].finditer(_log))
_missed = []
for _i, _h in enumerate(_heads):
    _lines = _log[_h.end():_heads[_i + 1].start() if _i + 1 < len(_heads) else len(_log)].split("\n")
    _at = next((_j for _j, _l in enumerate(_lines) if _mark.match(_l)), None)
    if _at is None:
        continue
    _block = [_lines[_at]]
    for _l in _lines[_at + 1:]:
        if not _l.strip() or (_lines[_at].startswith("- ") and not _l.startswith(" ")):
            break
        _block.append(_l)
    if " ".join(_read.get(_h.group(1), "").split()) != " ".join(_mark.sub("", "\n".join(_block)).split()):
        _missed.append(_h.group(1))
assert not _missed, _missed
assert _read.get("0.11.0", "").endswith("pass `--no-webkit`."), _read.get("0.11.0")

