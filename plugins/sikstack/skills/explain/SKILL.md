---
name: explain
description: "Explain code, a change or a subject as a short Library document (or, on request, a book), written from the code at HEAD, read once by fresh eyes, published Members-only."
argument-hint: "[<topic> | <path> | <PR, branch or range> | book <topic> | refresh <document> | translate <document> <lang>]"
---

# explain

Explain writes a document a person learns from. It runs in the operator's session, on any repo, with no phase, worktree or workspace.

## What it reads

**Scope follows where you run.** In a repo, the subject lives in that repo. At a multi-repo host (a `.sikstack/` whose `sikstack repo list` names product repos), it may span those repos; read each repo's rules files (`CLAUDE.md`, `AGENTS.md`) before you describe how that repo works.

**Sources, in this order:**

1. **The code at HEAD.** Read the files themselves, never your memory of them. Note the short commit (`git rev-parse --short HEAD`) you read at.
2. **The records, when there are any, for the why.** With a `.sikstack/` workspace, read through the engine, not its folders: `sikstack next` (what is active), `sikstack section <P> [<section>]` (one phase's notebook), `sikstack find <words>` (past work), `sikstack cold search <text>` and `sikstack cold fetch <phase|doc|path>` (archived phases, docs). Records add reasons; the code says what is true now. Where they disagree, the code wins and you say so.
3. **No records:** `git log` and PR bodies (`gh pr view`, when `gh` is signed in). A why you cannot find is said in one line ("the history does not say why"), never invented.
4. **The web, only for a subject the code does not hold** (a protocol, a library's own behaviour, a topic with no code): a short lookup, every page you used listed under Sources. When a subject is too big for a short lookup, say so and suggest a research phase; do not start one.

## What you are asked for

A document, unless it is one of these:

- **A change** (a PR, a branch, a range of commits, a phase): a change note, what the system does now, why it changed, what to watch. Read `git diff <base>...<head>`, the code at `<head>` and the PR body; organise by idea, never commit by commit.
- **A book, or a chapter added to one:** `reference/book.md`. A book asks once, with its plan: nothing is written before the operator confirms it.
- **A refresh of a document:** read the document and the commit it names under Sources; `git diff <that>..HEAD` over its files; rewrite only the sections whose code moved; publish it as the next version (`save --new-version --rel-path <path>`).
- **A translation:** one pass over the published body, every `{#id}`, every fenced block and the front matter kept byte for byte (compare them by a short script), then the front matter's `lang` set, no fresh-eyes read.
- **A tiny question** ("what does this flag do?"): answer in chat. No document.

**A document runs straight away.** Its first line to the operator names the reader you are writing for, the project it publishes to (the repo's folder name unless told otherwise) and that it publishes as **Members**. Do not wait for an answer.

Write in **English** unless the operator asks for another language. Only when the operator asks for the writer (`[writer]` in `.sikstack/config.toml`) does a translation or a Korean document's body come from it, by `${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/playbooks/writer.md`: its input is the published body (or your English draft), its context the document's summary, its audience and the terms kept as they are, and `--model <id>` only when the operator named one. If it fails, translate it yourself.

## A document's shape

**Learning is the default purpose:** the reader finishes able to do or explain something. No fixed outline; the subject decides the headings. By default:

1. **In one paragraph** (before the first heading): what the reader can do after reading, and the one idea it rests on.
2. **What it does:** the system as it works now, shown through its real code (fenced, the block titled with its path).
3. **How to use or change it:** the commands, the files to edit, the checks to run, each with its path.
4. **What is open**, in plain words: the agenda's **Proposed** and **Open** items (`sikstack agenda`, `agenda-show <agenda>`), or without a workspace the open issues and TODOs the code holds. Leave it out when there is nothing.
5. **Sources** (`## Sources {#sources-list}`): the code files with the commit, the PRs and records read (in plain words), the web pages used.

**Diagrams as the subject needs:** none, one or many; draw one where a flow, a structure or a sequence is easier seen than read. A quiz or a glossary only on request. The native Markdown the server accepts (callouts, diagrams, code titles, ids): `reference/blocks.md`.

## Writing

- **One reader, kept:** write to the reader your first line names, all the way through; name others by role, never the operator in the third person.
- **The example before the rule:** the code, the command or a worked case first, then what it means.
- **The why beside the what:** each step carries its reason, so the reader can handle a case the text missed.
- Short paragraphs, plain words, each term explained where it first appears. A few minutes' read: shorter, never less accurate.
- **A lesson, not a log:** release status, change logs, incident history and provenance go stale, so they stay out of the body (Sources only); a refresh rewrites the lesson, never appends a change log.
- **Each section stands alone, and nothing is said twice.** Search returns sections and an assistant quotes them, so a section names its subject in its first sentence and never leans on "as above". A short recap beats a pointer; a repeated passage is cut.
- **Korean reads as Korean:** a Korean document or translation takes Korean sentence order and terms (the English term once in brackets where it helps), never English word for word.
- **Cite code paths and PRs** (`server/main.py`, `#42`), never phase or slice ids, agenda ids or `.sikstack/` paths. The records feed the why; they are never the subject, a heading or a citation.
- Say only what the sources say. A gap is stated in one line, never filled from general knowledge.

## The fresh-eyes read, then one fix

Before publishing, dispatch one fresh-eyes reader (`reference/fresh-eyes.md`). Fix what it found once, then publish. There is no second round.

## Publishing

Keep the draft, the findings and any images in a scratch folder outside the repo (`${CLAUDE_PLUGIN_ROOT}/skills/do-whole-phase/reference/scratch.md`'s form, `sikstack-explain-XXXXXX`, removed after the publish); explain writes nothing into the repo or the workspace.

`sikstack library guide` is the whole contract of the Library's commands (signing in, `check` and `save`, versions, books, images, a self-hosted server): read it before the first publish in a session. Then `sikstack library check`, and `sikstack library save … --format native`. Explain's own rules on top:

- **`--share members` goes on a new document only, and on a new book's first chapter only:** only the org can read it. A refresh, a next version and every later chapter send no `--share`, so the item keeps the sharing it has. Any other change of sharing is the operator's (`sikstack library share <document rel_path | book slug> members|link|public`, or the reader's share switch).
- **A 409** (a document already at that path) is the same topic again: tell the operator its title and `rel_path`, and publish it as the next version on their word.
- **The key is never yours:** never ask for, read, print or pass it. With none, the operator signs the machine in, and the draft stays on disk until then.

## The report

End with: the document's URL (or the book's), the reader and project, the commit read, what the fresh-eyes read found and what you fixed, any finding you left and why, the gaps you stated, and, when the writer ran, its `usage=` line or the fallback and its reason.
