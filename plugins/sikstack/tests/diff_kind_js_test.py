#!/usr/bin/env python3
"""Words or code, the JS/TS reader's fail-closed cases (0.59.0): `phase scope <P> --base X --head Y` over one commit in a
scratch repo made with `sikstack init` (scripts/wf_diffkind.py, scripts/wf_diffkind_js.py; nothing leaves this machine).
tests/diff_kind_test.py holds the rest of the words-or-code cases.

- an ambiguous `/`: a real regex after `)`, `}`, `of`, `yield` or `await`, its body ending `+ * ? | (`, a later string
  on its line holding `/*`, `//` or a backtick (the template variant), in `.ts .tsx .js .mjs`, beside a real code
  change: code, every one of the 300 cells (one commit, each cell's path read from `--json`), and the review's own
  repros; true division after the same five words, TS `!/re/` and `a! / b`: words; a division line whose regex
  reading cannot finish: code;
- a keyword used as a name (0.60.0): each of `return typeof instanceof in new delete void throw case do else extends`
  after `.`, `?.` and as `this.#<word>`, then `/ total` with a later string holding `/*`, `//` or a backtick, or
  `<b> c` with a later `"</b>"` and `"/*"` (not in `.ts`), in `.ts .tsx .js .mjs`, beside a real code change: code,
  every one of the 540 cells, and the review's `counts.new / total`; a regex after `default`, `break`, `continue`,
  `debugger` or a label, or in TS after a type across a line break (and `!`, `<`), and TS `o.new! / total`: code; a
  real regex after each word as a keyword, `...new` and a TS division continued on the next line: words;
- a number's `.` (0.61.0): `1. in`, `1. instanceof`, `10.<tab>in`, `1_0. in` and `1.<newline>in` before `/a\\/*/` in
  `.ts .js .mjs`, and `1. <b> 2, g = "</b>", t = "/*"` in `.tsx .js .mjs`, beside a real code change: code;
  `1.5 / 2`, `1..toString() / 2` and `0x1.toString()`, a comment changed: words;
- a test title (0.61.0): in a repo where no JS/TS file calls a runner key, words for a title nothing else names (a
  non-test file saying `snapshot` too), `src/__tests__/sum.js` beside `src/sum.js`, `index.test.ts` in two packages
  and a path holding the raw title; code when renamed onto a sibling's title or named by a `playwright.config.ts`
  `grep:` or a `package.json` `-t` script; and code in a repo whose only runner key is one case's: a long title under
  a file-less `snapshotPathTemplate` with a helper's `toHaveScreenshot`, a `snapshotPathTemplate` folder, a
  jest-image-snapshot `customSnapshotsDir` helper, a helper's `toMatchSnapshot` (`__snapshots__` committed), a helper
  reading `currentTestName`, `toMatchImageSnapshot`, `toMatchSpecificSnapshot`, `toMatchDiffSnapshot` or `this.test`
  in the file, `this.currentTest` in a hook file, Vitest's `toMatchScreenshot` in the file or a helper, Cypress's
  `matchImageSnapshot` behind a support command, a helper's `toMatchFileSnapshot` or `toMatchInlineSnapshot`; words
  in a repo whose JS/TS says only React's `getSnapshot()`, a `photoSnapshot` name, `page.screenshot()` or
  `takeScreenshot`;
- a tool-read comment: a `// renovate:` change and a `// pragma:` removal are code; `// TODO:` and `// P109:` rewords
  are words;
- a comment-only change that leaves a `.ts` file non-UTF-8, read by the engine's own `_blob`: code.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 62, or alone:

    python3 plugins/sikstack/tests/diff_kind_js_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
# the engine's bytecode: cached under the suite's PYTHONPYCACHEPREFIX (about a third of a start), none written without one
NOBC = {} if os.environ.get("PYTHONPYCACHEPREFIX") else {"PYTHONDONTWRITEBYTECODE": "1"}

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
TMP = Path(tempfile.mkdtemp(prefix="diffkind-js-"))
HOME = TMP / "home"
HOME.mkdir()
(HOME / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
ENV = {k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")}
ENV.update(GIT_CONFIG_GLOBAL=str(HOME / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
           CLAUDE_CONFIG_DIR=str(HOME / "claude"), **NOBC)
FAILED = []

FILES = {
    "web/lib/div.js": 'const a = 1, b = 2, c = 3;\n// a note\nconst h = (a + b) / 2 / c;\nconst o = {valueOf() { return 4; }} / 2 / c;\n'
                      "var of = 4; var p = of / 2 / c;\nvar yield = 4; var q = yield / 2 / c;\nvar await = 4; var r = await / 2 / c;\n"
                      "const half = (a) / 2; // half of a\n",
    "web/lib/div2.js": "const a = 1, b = 2;\n// a note\nconst t = Math.max(a, b) / 2; /* inline */ const u = 1;\n",
    "web/lib/bang.ts": "declare const s: string, a: number | undefined, f: () => number | undefined;\n// a note\n"
                       "const ok = !/re+/.test(s);\nconst r = a! / 2;\nconst q = f()! / 2 / 3;\n",
    "web/lib/tools.ts": "// TODO: tidy\n// P109: the old label\nexport const v = 1;\n// renovate: datasource=npm depName=left-pad\n"
                        'export const w = "1.3.0";\n// pragma: allowlist nextline secret\nexport const k = "x";\n',
}
RX_LEAD = {")": "if (v) ", "}": "if (v) {} ", "of": "for (const m of ", "yield": "yield ", "await": "await "}
RX_LATER = {  # a later string on the regex's line, the lines after it, and the real code change the misread hides
    "/*": ('"src/**/*.ts");\n  const mode = "deploy";\n  /* end */\n  return mode;\n', '"deploy"', '"destroy"'),
    "//": ('"a/b//c", `\n// a line of the program\n`); // the ` above ends it\n  return 0;\n', "// a line", "// one line"),
    "`": ('"a/b`");\n  const prog = `\n// a line of the program\n`; // the ` above ends it\n  return prog;\n', "// a line", "// one line"),
}


def rx_cell(tok, body, later):
    """A real regex after `tok` whose body ends in `body`, a string holding `later` after it on its line."""
    head = {"yield": "function* g(v) {", "await": "async function g(v) {"}.get(tok, "function g(v) {")
    call = ".exec(v) ?? []) use(" if tok == "of" else ".test(v) && use("
    return f"{head}\n  {RX_LEAD[tok]}/a{body}/{call}{RX_LATER[later][0]}}}\nfunction use(...a) {{ return a; }}\n"


RX = {f"web/rx/{tn}-{bn}-{wn}.{x}": (t, b, w) for t, tn in zip(RX_LEAD, "paren brace of yield await".split())
      for b, bn in zip(("+", "*", "?", "|", "\\("), "plus star q bar open".split())
      for w, wn in zip(RX_LATER, ("block", "line", "tick")) for x in ("ts", "tsx", "js", "mjs")}
RX_REPROS = {  # the review's own: C01 (node prints deploy, then destroy) and the code reader's C1 and C9
    "src/deploy.mjs": ('const v = process.argv[2] ?? "";\nif (process.env.CI) /\\d+/.test(v) && console.log("src/**/*.ts");\n\n'
                       'export function run() {\n  return "deploy";\n}\n\n/** The second. */\nexport function other() {\n'
                       '  return 2;\n}\nconsole.log(run());\n', '"deploy"', '"destroy"'),
    "src/c1.ts": ('function f(s, ok) {\n  if (ok) /a|/.test(s) && log("/", "/*");\n  doSomething();\n  /* note */\n}\n',
                  "doSomething", "deleteEverything"),
    "src/c9.js": ('function g() {}\n/\\d+/.test(v) && go("a/", "/*");\nlaunch();\n/* end */\n', "launch", "abort"),
}
FILES.update({rel: rx_cell(*cell) for rel, cell in RX.items()})
FILES.update({rel: r[0] for rel, r in RX_REPROS.items()})
NAME_WORDS = "return typeof instanceof in new delete void throw case do else extends".split()
NAME_LEAD = {"dot": "o.{w}", "qdot": "o?.{w}", "priv": "this.#{w}"}
NAME_LATER = {  # what follows the name on its line, the lines after it, and the real code change a misread hides
    "block": ('/ total, glob = "src/**/*.ts";\n    const mode = "deploy";\n    /* end */\n    return [pct, glob, mode];\n',
              '"deploy"', '"destroy"'),
    "line": ('/ total, glob = "a/b//c", t = `\n// a line of the program\n`; // the ` above ends it\n    return [pct, glob, t];\n',
             "// a line", "// one line"),
    "tick": ('/ total, glob = "a/b`", t = `\n// a line of the program\n`; // the ` above ends it\n    return [pct, glob, t];\n',
             "// a line", "// one line"),
    "lt": ('<b> c, glob = "</b>", t = "/*";\n    const mode = "deploy";\n    /* end */\n    return [pct, glob, t, mode];\n',
           '"deploy"', '"destroy"'),  # a `<` read as a JSX tag would close at the string's `</b>`
}


def name_cell(lead, w, later):
    """A keyword used as a name (`o.new`, `o?.new`, `this.#new`) before a `/` (or `<`), a string after it on its line."""
    return (f"export class K {{\n  #{w} = 4;\n  g(o, total, b, c) {{\n    const pct = {NAME_LEAD[lead].format(w=w)} "
            f"{NAME_LATER[later][0]}  }}\n}}\n/** The other. */\nexport const other = 2;\n")


NAME = {f"web/name/{ln}-{w}-{lt}.{x}": (ln, w, lt) for ln in NAME_LEAD for w in NAME_WORDS for lt in NAME_LATER
        for x in ("ts", "tsx", "js", "mjs") if not (lt == "lt" and x == "ts")}
KW_RE = {  # each word as a keyword before a real regex: a comment change beside it stays words
    "return": "function f(s) {\n  return /a+/.test(s);\n}\n", "typeof": "const t = typeof /x/;\n",
    "instanceof": "const i = {} instanceof /x/.constructor;\n", "in": 'const n = "source" in /x/;\n',
    "new": 'const r = new /x/.constructor("y");\n', "delete": "const d = delete /x/.lastIndex;\n",
    "void": "const v = void /x/;\n", "throw": "function h() {\n  throw /x/;\n}\n",
    "case": "function c(s) {\n  switch (s) {\n    case /x/: return 1;\n  }\n  return 0;\n}\n",
    "do": 'let k = 0;\ndo /x/.test("x") && k++; while (k < 1);\n',
    "else": "function e(s) {\n  if (!s) return 0;\n  else /a+/.test(s);\n  return 1;\n}\n",
    "extends": "class R extends /x/.constructor {}\n", "default": "export default /a+/;\n",
    "break": 'for (;;) {\n  break\n  /a+/.test("x");\n}\n',
}
KW = {f"web/kw/{w}.{x}": "// a note\n" + body for w, body in KW_RE.items() for x in ("ts", "tsx", "js", "mjs")}
TAIL = 'const mode = "deploy";\n/* end */\n'
HIDE = '/a\\/*/.test("x");\n' + TAIL  # a regex whose division reading opens a comment
LEAD_CODE = {  # a reserved word or a TS line break before a real regex (or JSX); a misread hides "deploy" -> "destroy"
    "web/lead/default.mjs": "export default " + HIDE, "web/lead/default.jsx": "export default <p>a /* b</p>;\n" + TAIL,
    "web/lead/break.js": "for (;;) {\n  break\n  " + HIDE + "}\n", "web/lead/continue.js": "for (;;) {\n  continue\n  " + HIDE + "}\n",
    "web/lead/label.js": "a: for (;;) {\n  break a\n  " + HIDE + "}\n", "web/lead/debugger.js": "debugger\n" + HIDE,
    "web/lead/type.ts": "let x: Foo\n" + HIDE, "web/lead/array.ts": "let x: Foo[]\n" + HIDE,
    "web/lead/literal.ts": 'type A = "x"\n' + HIDE, "web/lead/bang.ts": "let x: Foo\n!" + HIDE,
    "web/lead/jsx.tsx": "let x: Foo\n<p>a /* b</p>;\n" + TAIL,
    "web/lead/nonnull.ts": 'declare const o: any, total: number;\nconst pct = o.new! / total, glob = "src/**/*.ts";\n' + TAIL,
}
LEAD_WORDS = {"web/lead/spread.ts": "// a note\nconst a = [...new Set([1])], b = [...typeof /x/];\nconst q = a\n  / b / c;\n"}
FILES.update({rel: name_cell(*cell) for rel, cell in NAME.items()})
FILES.update(KW)
FILES.update(LEAD_CODE)
FILES.update(LEAD_WORDS)
DOT_TAIL = 'const mode = "deploy";\n/* end */\n'  # a number's `.` then a keyword, `/` or `<`: a misread hides "deploy"
DOT_LINES = {"1. in": "const n = 1. in /a\\/*/;\n", "1. instanceof": "const n = 1. instanceof /a\\/*/.constructor;\n",
             "10.<tab>in": "const n = 10.\tin /a\\/*/;\n", "1_0. in": "const n = 1_0. in /a\\/*/;\n",
             "1.<newline>in": "const n = 1.\nin /a\\/*/;\n"}
DOT_CODE = {f"web/dot/{k}.{x}": (label, line + DOT_TAIL) for k, (label, line) in enumerate(DOT_LINES.items()) for x in ("ts", "js", "mjs")}
DOT_CODE.update({f"web/dot/lt.{x}": ("1. <b>", 'const b = 0;\nconst n = 1. <b> 2, g = "</b>", t = "/*";\n' + DOT_TAIL) for x in ("tsx", "js", "mjs")})
DOT_WORDS = {f"web/dot/{k}-w.{x}": (label, "// a note\n" + line) for k, (label, line) in enumerate(
    {"1.5 / 2": "const h = 1.5 / 2;\n", "1..toString() / 2": "const s = 1..toString() / 2;\n",
     "0x1.toString()": "const x = 0x1.toString() / 2, y = 0x1.toString(16);\n"}.items()) for x in ("ts", "tsx", "js", "mjs")}
FILES.update({rel: cell[1] for rel, cell in {**DOT_CODE, **DOT_WORDS}.items()})
FREE_TITLES = {  # test titles in a repo where no JS/TS file calls a runner key
    "src/sum.js": "export const sum = (a, b) => a + b;\n",
    "src/__tests__/sum.js": 'import { sum } from "../sum";\nit("adds two numbers", () => {\n  expect(sum(1, 2)).toBe(3);\n});\n',
    "packages/a/index.test.ts": 'it("adds rows", () => {});\n', "packages/b/index.test.ts": 'it("drops rows", () => {});\n',
    "web/free/tidy.test.ts": 'it("keeps the order", () => {});\n',
    "web/lib/state.ts": "// a snapshot of the state\nexport function snapshot(s) { return { ...s }; }\n",
    "web/raw/menu.test.ts": 'it("opens the menu", () => {});\n', "web/fixtures/opens the menu.json": "{}\n",
    "e2e/home.spec.ts": 'test("opens the door", () => {});\ntest("closes the door", () => {});\n',
    "e2e/cart.spec.ts": 'test("checks out a cart", () => {});\n', "playwright.config.ts": "export default { grep: /checks out a cart/ };\n",
    "e2e/bill.spec.ts": 'test("pays the bill", () => {});\n', "package.json": '{"scripts": {"pay": "vitest -t \\"pays the bill\\""}}\n',
}
LONG = "renders the checkout summary with every discount code applied and the shipping estimate for a far region"
PW_LOOK = "import { expect } from '@playwright/test';\nexport async function look(page) {\n  await expect(page).toHaveScreenshot();\n}\n"
KEYED = [  # (name, its files, the only ones in the repo calling a runner key, then (test file, old, new))
    ("a long title, a file-less snapshotPathTemplate, a helper's toHaveScreenshot (Playwright trims the stored name)", {
        "long/playwright.config.ts": "export default { snapshotPathTemplate: '{testDir}/__screenshots__/{arg}{ext}' };\n",
        "long/e2e/helpers.ts": PW_LOOK, "long/e2e/checkout.spec.ts": 'import { look } from "./helpers";\n'
                                                              f'test("{LONG}", async ({{ page }}) => {{\n  await look(page);\n}});\n',
        "long/e2e/__screenshots__/renders-the-checkout-summary-with-every-discou-01542-ed-and-the-shipping-estimate-for-a-far-region-1.png":
            "png\n"}, ("long/e2e/checkout.spec.ts", " far ", " near ")),
    ("a Playwright helper's toHaveScreenshot, a snapshotPathTemplate folder", {
        "pw/playwright.config.ts": "export default { snapshotPathTemplate: '{testDir}/__screenshots__/{testFilePath}/{arg}{ext}' };\n",
        "pw/e2e/helpers.ts": PW_LOOK, "pw/e2e/hatch.spec.ts": 'import { look } from "./helpers";\n'
                                                            'test("opens the hatch", async ({ page }) => {\n  await look(page);\n});\n',
        "pw/e2e/__screenshots__/hatch.spec.ts/opens-the-hatch-1.png": "png\n"}, ("pw/e2e/hatch.spec.ts", "the hatch", "the gate")),
    ("a jest-image-snapshot customSnapshotsDir helper", {
        "web/jis/look.ts": 'export function look(img) {\n  expect(img).toMatchImageSnapshot({ customSnapshotsDir: "web/jis/shots" });\n}\n',
        "web/jis/button.test.ts": 'import { look } from "./look";\nit("draws the button", () => {\n  look(1);\n});\n',
        "web/jis/shots/button-test-ts-draws-the-button-1-snap.png": "png\n"}, ("web/jis/button.test.ts", "draws the", "paints the")),
    ("an imported helper's toMatchSnapshot (__snapshots__ committed)", {
        "web/helper/helpers.ts": "export function snap(x) {\n  expect(x).toMatchSnapshot();\n}\n",
        "web/helper/card.test.ts": 'import { snap } from "./helpers";\nit("renders a card", () => {\n  snap(1);\n});\n',
        "web/helper/__snapshots__/card.test.ts.snap": "exports[`renders a card 1`] = `1`;\n"}, ("web/helper/card.test.ts", "renders a", "draws a")),
    ("a helper elsewhere reading expect.getState().currentTestName", {
        "web/setup/name.ts": "export const name = () => expect.getState().currentTestName;\n",
        "web/rows/list.test.ts": 'it("lists the rows", () => {});\n'}, ("web/rows/list.test.ts", "lists the", "shows the")),
    ("toMatchImageSnapshot in the file", {
        "web/image/page.test.ts": 'it("looks right", async () => {\n  expect(await shot()).toMatchImageSnapshot();\n});\n'},
     ("web/image/page.test.ts", "looks right", "looks fine")),
    ("toMatchSpecificSnapshot in the file", {
        "web/specific/a.test.ts": 'it("matches one", () => {\n  expect(1).toMatchSpecificSnapshot("./a.shot");\n});\n'},
     ("web/specific/a.test.ts", "matches one", "matches two")),
    ("toMatchDiffSnapshot in the file", {
        "web/specific/b.test.ts": 'it("differs once", () => {\n  expect(1).toMatchDiffSnapshot(2);\n});\n'},
     ("web/specific/b.test.ts", "differs once", "differs twice")),
    ("this.test.title in the file", {
        "web/mocha/db.test.js": 'describe("the db", function () {\n  it("saves a row", function () {\n    log(this.test.title);\n  });\n});\n'},
     ("web/mocha/db.test.js", "saves a row", "stores a row")),
    ("this.currentTest in a hook file", {
        "web/mocha/hooks.js": "afterEach(function () { log(this.currentTest.state); });\n",
        "web/mocha/cur.test.js": 'it("loads a row", () => {});\n'}, ("web/mocha/cur.test.js", "loads a row", "reads a row")),
    ("Vitest toMatchScreenshot in the file", {
        "web/vt/button.test.ts": 'import { page } from "@vitest/browser/context";\nit("draws the button", async () => {\n'
                                 '  await expect.element(page.getByRole("button")).toMatchScreenshot();\n});\n',
        "web/vt/__screenshots__/button.test.ts/draws-the-button-1-chromium-darwin.png": "png\n"},
     ("web/vt/button.test.ts", "draws the button", "paints the button")),
    ("Vitest toMatchScreenshot in a helper (its image committed)", {
        "web/vh/look.ts": 'import { page } from "@vitest/browser/context";\n'
                          'export const look = () => expect.element(page.getByRole("main")).toMatchScreenshot();\n',
        "web/vh/home.test.ts": 'import { look } from "./look";\nit("shows the home page", async () => {\n  await look();\n});\n',
        "web/vh/__screenshots__/home.test.ts/shows-the-home-page-1-chromium-darwin.png": "png\n"},
     ("web/vh/home.test.ts", "shows the home", "opens the home")),
    ("Cypress matchImageSnapshot behind a support command (its image committed)", {
        "cypress/support/e2e.js": 'import { addMatchImageSnapshotCommand } from "@simonsmith/cypress-image-snapshot/command";\n'
                                  'addMatchImageSnapshotCommand();\nCypress.Commands.add("look", () => cy.matchImageSnapshot());\n',
        "cypress/e2e/home.spec.js": 'it("opens the home page", () => {\n  cy.visit("/");\n  cy.look();\n});\n',
        "cypress/snapshots/home.spec.js/opens the home page.snap.png": "png\n"},
     ("cypress/e2e/home.spec.js", "opens the home", "shows the home")),
] + [(name, {**files, "web/fam/list.test.ts": 'it("lists the rows", () => {});\n'}, ("web/fam/list.test.ts", "lists the", "shows the"))
     for name, files in (
         ("Vitest toMatchScreenshot in a helper", {"web/fam/look.ts": "export const look = (el) => expect.element(el).toMatchScreenshot();\n"}),
         ("Cypress matchImageSnapshot in a support command",
          {"cypress/support/e2e.js": 'Cypress.Commands.add("look", () => cy.matchImageSnapshot());\n'}),
         ("toMatchFileSnapshot in a helper", {"web/fam/f.ts": "export const f = (x) => expect(x).toMatchFileSnapshot('./out.txt');\n"}),
         ("toMatchInlineSnapshot in a helper", {"web/fam/g.ts": "export const g = (x) => expect(x).toMatchInlineSnapshot();\n"}))]
UNKEYED = [(name, {**files, "web/fam/list.test.ts": 'it("lists the rows", () => {});\n'}, ("web/fam/list.test.ts", "lists the", "shows the"))
           for name, files in (  # a name the runner-key call pattern must not take: words
               ("React getSnapshot", {"web/fam/store.ts": "export const s = useSyncExternalStore(subscribe, getSnapshot);\n"
                                                         "const now = getSnapshot();\n"}),
               ("a photoSnapshot name", {"web/fam/p.ts": "export const photoSnapshot = 1;\n"}),
               ("page.screenshot() and takeScreenshot",
                {"web/fam/s.ts": "await page.screenshot({ path: 'a.png' });\nexport const takeScreenshot = 1;\n"}),
               ("nothing else", {}))]
FILES["src/name.mjs"] = ('const counts = {new: 4}, total = 2;\nexport const pct = counts.new / total; export const glob = "src/**/*.ts";\n'
                         'export function mode() {\n  return "deploy";\n}\n\n/** The other. */\nexport const other = 2;\n')


def run(cwd, *cmd):
    p = subprocess.run([str(c) for c in cmd], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return p.returncode, p.stdout + p.stderr


def git(cwd, *args):
    rc, out = run(cwd, "git", *args)
    assert rc == 0, (args, out)
    return out.strip()


def eng(cwd, *args):
    return run(cwd, sys.executable, ENG, *args)


os.environ.update(ENV)  # the in-process classifier's git reads take the test's git config too
sys.path.insert(0, str(ENG.parent))
sys.dont_write_bytecode = "PYTHONDONTWRITEBYTECODE" in NOBC  # no scripts/__pycache__ beside the sources without a prefix
import wf_diffkind  # noqa: E402
from wf_diffkind import diff_kind, diff_line  # noqa: E402
SCOPE_SPEC = [".", ":(exclude).sikstack"]  # phase scope's product pathspec in a repo holding its own .sikstack/


class _Blobs:
    """`wf_diffkind._blob` over one `git cat-file --batch` per repo: a blob's UTF-8 text, else None, as `_blob` reads it
    with one `git cat-file blob` per file side (two thousand starts here, half of this test's time). The CLI cases,
    and the non-UTF-8 case (its answer hangs on the reader), run the engine's own `_blob`."""

    def __init__(self):
        self.procs = {}

    def __call__(self, cwd, sha):
        proc = self.procs.get(str(cwd))
        if proc is None:
            proc = self.procs[str(cwd)] = subprocess.Popen(["git", "cat-file", "--batch"], cwd=str(cwd),
                                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        proc.stdin.write(sha.encode() + b"\n")
        proc.stdin.flush()
        head = proc.stdout.readline().split()
        if len(head) != 3:  # `<sha> missing` (or ambiguous): git cat-file blob fails
            return None
        data = proc.stdout.read(int(head[2]))
        proc.stdout.read(1)
        if head[1] != b"blob":
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def close(self):
        for proc in self.procs.values():
            proc.stdin.close()
            proc.wait()


ENGINE_BLOB = wf_diffkind._blob
wf_diffkind._blob = BLOBS = _Blobs()


def scope(cwd, base, head, as_json=False, engine_blob=False):
    """`phase scope P1 --base <base> --head <head> [--json]`'s diff= line (or its JSON's `diff`), the classifier called
    in-process (`wf_diffkind`, the function phase scope calls with this pathspec): an engine start per case was most
    of this test's time. The regex matrix is checked once through the CLI too, which must agree. engine_blob: the
    engine's own `_blob` reads the blobs, not the batch reader."""
    wf_diffkind._blob = ENGINE_BLOB if engine_blob else BLOBS
    try:
        result = diff_kind(base, head, cwd=cwd, pathspec=SCOPE_SPEC)
        return 0, json.dumps({"diff": result}) if as_json else diff_line(result)
    except Exception as exc:  # noqa: BLE001 - a crash is a failed case, as the CLI's traceback was
        return 1, repr(exc)
    finally:
        wf_diffkind._blob = BLOBS


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + ("" if ok else f" -- {detail}"))
    if not ok:
        FAILED.append(name)


def write(repo, rel, text):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def commit(repo, msg):
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", msg)
    return git(repo, "rev-parse", "HEAD")


try:
    repo = TMP / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for rel, text in FILES.items():
        write(repo, rel, text)
    commit(repo, "chore: base")
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy")):
        rc, out = eng(repo, *args)
        assert rc == 0, (args, out)

    def case(name, rel, pairs, want):
        """One commit replacing each (old, new) of `pairs` once in `rel`, then phase scope over it."""
        text = (repo / rel).read_text()
        for old, new in pairs:
            assert text.count(old) == 1, (rel, old)
            text = text.replace(old, new)
        base = git(repo, "rev-parse", "HEAD")
        write(repo, rel, text)
        rc, out = scope(repo, base, commit(repo, f"test: {name}"))
        line = ([ln.strip() for ln in out.splitlines() if ln.strip().startswith("diff=")] or ["<no diff= line>"])[0]
        check(f"{name}: {want}", rc == 0 and line.startswith(f"diff={want}") and (want == "words" or rel in line), f"rc={rc} {line}")

    # a `/` after `)`, `}`, `of`, `yield` or `await` is read both ways to its line's end; a real regex there hides no
    # code change. One commit changes all 300 cells and the repros; each is checked by its own path in the --json answer.
    base_rx = git(repo, "rev-parse", "HEAD")
    for rel, swap in [(rel, RX_LATER[cell[2]][1:]) for rel, cell in RX.items()] + [(rel, r[1:]) for rel, r in RX_REPROS.items()]:
        write(repo, rel, (repo / rel).read_text().replace(*swap))
    head_rx = commit(repo, "test: the regex matrix")
    rc, out = scope(repo, base_rx, head_rx, as_json=True)
    try:
        kinds = {f["path"]: f["kind"] for f in json.loads(out)["diff"]["files"]}
    except Exception:  # noqa: BLE001
        kinds = {}
    crc, cout = eng(repo, "phase", "scope", "P1", "--base", base_rx, "--head", head_rx, "--json")
    try:
        cli = {f["path"]: f["kind"] for f in json.loads(cout)["diff"]["files"]}
    except Exception:  # noqa: BLE001
        cli = {}
    check(f"the CLI agrees: phase scope --json over the regex matrix gives every one of its {len(kinds)} files the kind the "
          "in-process call gives", crc == 0 and len(kinds) > 300 and cli == kinds, f"rc={crc} {cout[-400:]}")
    for tok in RX_LEAD:
        for x in ("ts", "tsx", "js", "mjs"):
            cells = [rel for rel, cell in RX.items() if cell[0] == tok and rel.endswith(f".{x}")]
            bad = [rel for rel in cells if kinds.get(rel) != "code"]
            check(f"a regex after {tok}: every body end and later string, {len(cells)} .{x} cells: code", not bad, f"rc={rc} {bad}")
    for rel in ("web/rx/paren-plus-tick.js", *RX_REPROS):  # the template variant, then the review's repros
        check(f"{'the template variant: ' if rel.startswith('web/') else 'a review repro: '}{rel}: code", kinds.get(rel) == "code",
              str(kinds.get(rel)))
    # a keyword after `.`, `?.` or `#` is a name, a reserved word leads a regex, a TS line break may end a type: one
    # commit changes every cell, each checked by its own path in the --json answer
    base_nm = git(repo, "rev-parse", "HEAD")
    swaps = [(rel, NAME_LATER[cell[2]][1:]) for rel, cell in NAME.items()] + [(rel, ('"deploy"', '"destroy"')) for rel in LEAD_CODE]
    swaps += [(rel, ("// a note", "// one note")) for rel in (*KW, *LEAD_WORDS, *DOT_WORDS)] + [("src/name.mjs", ('"deploy"', '"destroy"'))]
    swaps += [(rel, ('"deploy"', '"destroy"')) for rel in DOT_CODE]
    for rel, swap in swaps:
        write(repo, rel, (repo / rel).read_text().replace(*swap))
    rc, out = scope(repo, base_nm, commit(repo, "test: the name matrix"), as_json=True)
    try:
        kinds = {f["path"]: f["kind"] for f in json.loads(out)["diff"]["files"]}
    except Exception:  # noqa: BLE001
        kinds = {}
    for w in NAME_WORDS:
        for x in ("ts", "tsx", "js", "mjs"):
            cells = [rel for rel, cell in NAME.items() if cell[1] == w and rel.endswith(f".{x}")]
            bad = [rel for rel in cells if kinds.get(rel) != "code"]
            check(f"`.{w}`, `?.{w}`, `#{w}` before a / or <, {len(cells)} .{x} cells: code", not bad, f"rc={rc} {bad}")
    for rel in ("src/name.mjs", *LEAD_CODE):
        check(f"{'the review repro' if rel.startswith('src/') else 'a lead by exact grammar'}: {rel}: code", kinds.get(rel) == "code",
              str(kinds.get(rel)))
    for w in KW_RE:
        bad = {rel: kinds.get(rel) for rel in KW if rel.startswith(f"web/kw/{w}.") and kinds.get(rel) != "words"}
        check(f"a real regex after `{w}`, a comment changed, .ts .tsx .js .mjs: words", not bad, str(bad))
    for rel in LEAD_WORDS:
        check(f"`...new`, `...typeof /x/` and a TS division across a line, a comment changed: {rel}: words",
              kinds.get(rel) == "words", str(kinds.get(rel)))
    for cells, want in ((DOT_CODE, "code"), (DOT_WORDS, "words")):
        for label in dict.fromkeys(cell[0] for cell in cells.values()):
            group = [rel for rel, cell in cells.items() if cell[0] == label]
            bad = {rel: kinds.get(rel) for rel in group if kinds.get(rel) != want}
            check(f"after a number's `.`: `{label}`, {'a code change' if want == 'code' else 'a comment changed'}, "
                  f"{' '.join('.' + rel.rsplit('.', 1)[1] for rel in group)}: {want}", not bad, str(bad))
    case("true division after ), }, of, yield and await, a comment changed", "web/lib/div.js", [("// a note", "// one note")], "words")
    case("a division line whose regex reading cannot finish", "web/lib/div2.js", [("// a note", "// one note")], "code")
    case("TS !/re/ and a! / b, a comment changed", "web/lib/bang.ts", [("// a note", "// one note")], "words")
    case("TS !/re/, its regex changed", "web/lib/bang.ts", [("/re+/", "/ra+/")], "code")

    # a tool-read comment is a directive
    case("// renovate: changed", "web/lib/tools.ts", [("left-pad", "right-pad")], "code")
    case("// pragma: removed", "web/lib/tools.ts", [("// pragma: allowlist nextline secret\n", "")], "code")
    case("// TODO: and // P109: rewords", "web/lib/tools.ts", [("TODO: tidy", "TODO: tidy it"), ("the old label", "the label")], "words")

    # a title in a repo where no JS/TS file calls a runner key: words, unless another file holds its text or it has a twin
    for rel, text in FREE_TITLES.items():
        write(repo, rel, text)
    commit(repo, "test: the free titles")
    for name, rel, old, new, want in (
            ("a title nothing else names (a non-test file says snapshot)", "web/free/tidy.test.ts", "the order", "the sort order", "words"),
            ("src/__tests__/sum.js beside src/sum.js", "src/__tests__/sum.js", "two numbers", "two values", "words"),
            ("index.test.ts in two packages", "packages/a/index.test.ts", "adds rows", "appends rows", "words"),
            ("a tracked path holding the raw title", "web/raw/menu.test.ts", "opens the menu", "shows the menu", "words"),
            ("a title renamed onto its sibling's (a duplicate)", "e2e/home.spec.ts", '"closes the door"', '"opens the door"', "code"),
            ("a title a playwright.config.ts grep: names", "e2e/cart.spec.ts", "checks out a cart", "pays for a cart", "code"),
            ("a title a package.json script's -t names", "e2e/bill.spec.ts", "pays the bill", "settles the bill", "code")):
        case(name, rel, [(old, new)], want)
    # a runner key called anywhere: each case's files are the only ones calling one, added before it and removed after
    for (name, files, (rel, old, new)), want in [(k, "code") for k in KEYED] + [(k, "words") for k in UNKEYED]:
        for f, text in files.items():
            write(repo, f, text)
        commit(repo, f"test: set up {name}")
        case(f"a title, the repo {'calling a runner key' if want == 'code' else 'calling none'}: {name}", rel, [(old, new)], want)
        for f in files:
            (repo / f).unlink()
        commit(repo, f"test: tear down {name}")
    # a comment-only change that leaves the file non-UTF-8: the engine's own reader finds no text, so code
    base_nu = git(repo, "rev-parse", "HEAD")
    tools = (repo / "web/lib/tools.ts").read_bytes()
    assert tools.count(b"// TODO: tidy") == 1
    (repo / "web/lib/tools.ts").write_bytes(tools.replace(b"// TODO: tidy", "// TODO: tidy the café".encode("latin-1")))
    rc, out = scope(repo, base_nu, commit(repo, "test: a non-UTF-8 comment"), engine_blob=True)
    line = ([ln.strip() for ln in out.splitlines() if ln.strip().startswith("diff=")] or ["<no diff= line>"])[0]
    check("a comment-only change leaving a .ts file non-UTF-8 (the engine's reader): code",
          rc == 0 and line.startswith("diff=code") and "web/lib/tools.ts" in line, f"rc={rc} {line}")
finally:
    BLOBS.close()
    shutil.rmtree(TMP, ignore_errors=True)

print(f"diff_kind_js_test: {'FAIL' if FAILED else 'PASS'} ({len(FAILED)} failed)")
sys.exit(1 if FAILED else 0)
