# sikstack

[한국어](README.ko.md)

sikstack is a workflow for Claude Code. You ask for a change. The agent writes it up as a **phase**, cuts it into
**slices**, runs each slice on its own executor, and reviews the result. Then it stops for you to walk it before it
lands.

The plans, verdicts and decisions stay on your machine, in your repo's hidden `.sikstack/` folder. They stay out of
the repo's history.

## Install

**Needs** Claude Code, signed in, `git`, and `python3` 3.8 or later. No server, no key, no Docker. **Costs:** it runs on
your own Claude plan, and a phase runs several agents. sikstack.com is free.

In Claude Code:

    /plugin marketplace add sikstack/sikstack
    /plugin install sikstack@sikstack
    /sikstack:setup

If the install says "1 userConfig option not yet set", that is the optional email: skip it. Run `/sikstack:setup` once
per machine. Then, in any git repository:

    /sikstack:sik-mode

`sik-mode` reads where the repo stands and offers the next step.

### Antigravity

sikstack also runs in Antigravity. In a terminal; the same line updates it:

    agy plugin install https://github.com/sikstack/sikstack/tree/main/plugins/sikstack-antigravity

### Moving an older install

An install made before 23 December 2026 may not update: Claude Code says "this GitHub address may belong to somebody
else now", because this repository was created again under the same name. It keeps working, but gets no new releases.
Move it once, in a terminal, then restart Claude Code:

    claude plugin uninstall sikstack@sikstack --keep-data
    claude plugin marketplace remove sikstack
    claude plugin marketplace add sikstack/sikstack
    claude plugin install sikstack@sikstack

The first step keeps the plugin's data folder (its install id, saved sign-in and registration), which removing the
marketplace alone would delete. If you had set the optional email, add `--config email=<address>` to the last command.

## No account needed

Setup registers a random install id and the plugin version at sikstack.com, and an email if you give one. Nothing else
leaves your machine, and your work stays there. If sikstack.com can't be reached, setup finishes and registers later.

Linking is optional: to see your work on the web, run `/sikstack:link` in the repo (it needs an account). It opens a
page on sikstack.com with a short code: check it matches, sign in, and press Connect. The repo's earlier work uploads.

## On the web

<https://sikstack.com> is for signed-in users. It is open to a few people for now, through a waitlist.

- **Workspace**: a repo's agenda, its phases, slices and verdicts, and its docs.
- **Library**: books and documents your agents write for you, grounded in the code. Read, listen, or review with a
  quiz. Search in English and Korean. Make a project's documents public. From a terminal, `sikstack library`
  saves, searches and reads it. It needs an account and `sikstack library login`, once per machine, by an org owner;
  a member pastes a key an owner made.
- **Feedback**: what your users said, captured from your product with a capture-only key.

## Open source

All of sikstack is MIT licensed and developed here: the plugin and the services behind sikstack.com.

- **Report a bug or ask for a change:** [open an issue](https://github.com/sikstack/sikstack/issues). To tell us
  without a public issue, run `/sikstack:feedback` in Claude Code or press **Send feedback** on
  <https://sikstack.com>.
- **Send a change:** [open a pull request](https://github.com/sikstack/sikstack/pulls).
  [`CONTRIBUTING.md`](CONTRIBUTING.md) says how to set up and what to run first.
- **Report a security hole:** privately, never in an issue: see [`SECURITY.md`](SECURITY.md).

## What is in this repository

- `plugins/sikstack/`: the plugin: the workflow engine, its skills, agents and hooks
  ([`CHANGELOG.md`](plugins/sikstack/CHANGELOG.md)). Its `/sikstack:explain` skill writes a document or a book from
  your code and publishes it to your Library.
- `plugins/sikstack-antigravity/`: the same plugin built for Antigravity. A workflow writes it; never edit it by hand.
- `server/`, `web/`, `mcp-server/`, `tools/listen-runner/`: the services behind sikstack.com.
- `.claude-plugin/marketplace.json`: the marketplace that lists the plugin.

## Credits

sikstack is my take on [pstack](https://github.com/cursor/plugins/tree/main/pstack), Lauren Tan's plugin for Claude
Code and Cursor. It took her principles: install and go, no account, one setup, an entry point that routes the work.
It took pstack's ideas, not its code. sikstack is not a fork of pstack, and is not affiliated with or endorsed by
Cursor or Lauren Tan. See [`NOTICE`](NOTICE).

## License

MIT, see [`LICENSE`](LICENSE).
