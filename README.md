# sikstack

sikstack is a workflow for Claude Code. You ask for a change. The agent writes it up as a **phase**, cuts it into
**slices**, runs each slice on its own executor, and reviews the result. Then it stops for you to walk it before it
lands.

The plans, verdicts and decisions stay on your machine, in your repo's hidden `.sikstack/` folder. They stay out of
the repo's history.

This repository is the plugin's marketplace. It is generated at each release of the plugin and never edited by hand.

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

## Moving from the old marketplace

Before 0.24.0, sikstack was installed from another marketplace, which will stop getting releases. Move an install
once, in a terminal, then restart Claude Code:

    claude plugin uninstall sikstack@sikstack --keep-data
    claude plugin marketplace remove sikstack
    claude plugin marketplace add sikstack/sikstack
    claude plugin install sikstack@sikstack

The first step keeps the plugin's data folder (its install id, saved sign-in and registration), which removing the
marketplace alone would delete. If you had set the optional email, add `--config email=<address>` to the last command.
Until you move, a session prints these steps once.

## No account needed

Setup registers a random install id and the plugin version at sikstack.com, and an email if you give one. Nothing else
leaves your machine, and your work stays there. If sikstack.com can't be reached, setup finishes and registers later.

Linking is optional: to see your work on the web, run `/sikstack:link` in the repo (it needs an account). It opens a
page on sikstack.com with a short code: check it matches, sign in, and press Connect. The repo's earlier work uploads.

## On the web

<https://sikstack.com> is for signed-in users.

- **Workspace**: a repo's agenda, its phases, slices and verdicts, and its docs.
- **Library**: books and documents your agents write for you, grounded in the code. Read, listen, or review with a
  quiz. Search in English and Korean. From a terminal, `sikstack library` saves, searches and reads it.
- **Feedback**: what your users said, captured from your product with a capture-only key.

## Problems and requests

Run `/sikstack:feedback` in Claude Code, or press **Send feedback** on <https://sikstack.com>. This repository takes no
issues or pull requests: it is generated.

## What is here

- `plugins/sikstack/`: the plugin: the workflow engine, its skills, agents and hooks
  ([`CHANGELOG.md`](plugins/sikstack/CHANGELOG.md)).
- `.claude-plugin/marketplace.json`: the marketplace that lists the plugin.
- `.github/`: the uptime check of sikstack.com.

## Credits

sikstack is its author's take on [pstack](https://github.com/cursor/plugins/tree/main/pstack), Lauren Tan's plugin for
Claude Code and Cursor. It took pstack's ideas, not its code. sikstack is not a fork of pstack, and is not affiliated
with or endorsed by Cursor or Lauren Tan. See [`NOTICE`](NOTICE).

## License

MIT, see [`LICENSE`](LICENSE).
