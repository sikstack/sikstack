# Contributing

Bug reports, ideas and pull requests are welcome.

- **A bug or an idea:** [open an issue](https://github.com/sikstack/sikstack/issues). For a bug, say what you ran, what
  you expected and what happened, with the plugin's version (`claude plugin list` shows it).
- **A security hole:** never in an issue. See [`SECURITY.md`](SECURITY.md).
- **A large change:** open an issue first, so we can agree on it before you write it.

## Set up

You need `git`, [`uv`](https://docs.astral.sh/uv/), Node.js 22.13 or later and `pnpm` 10. Fork the repository, clone
your fork, then at its top:

    uv sync
    pnpm --dir web install
    pnpm --dir web exec next typegen

The last line writes the types that `pnpm --dir web typecheck` reads.

For the plugin alone you can skip these: it needs only `git`, `bash`, Node.js and `python3` 3.8 or later.

## Run the checks for what you changed

- **The API** (`server/`, `alembic/`, `tests/`): `uv run pytest`. Tests that need Postgres are skipped unless
  `KB_TEST_DATABASE_URL` names one; CI runs them.
- **The MCP server and the Listen runner** (`mcp-server/`, `tools/listen-runner/`): `uv run pytest`, from that folder.
- **The web app** (`web/`): `pnpm --dir web typecheck`, `pnpm --dir web lint` and `pnpm --dir web test`.
- **The plugin** (`plugins/sikstack/`): `python3 plugins/sikstack/tests/run_smoke.py --since origin/main` runs the tests
  your change can affect; without `--since` it runs them all.
- **The Feedback skill** (`skills/vocky-feedback/SKILL.md`): copy it over `web/public/feedback/SKILL.md`, then
  `python3 scripts/skills_parity.py`.

## A change to the plugin needs a version

Users get an update only when the version changes. In the same pull request, raise `version` in
`plugins/sikstack/.claude-plugin/plugin.json` above the one on `main`, and add its entry at the top of
`plugins/sikstack/CHANGELOG.md`. CI checks both. We may change the number when we merge.

Leave `plugins/sikstack-antigravity/` alone: a workflow writes it from `plugins/sikstack/` after a merge.

## Your pull request

- Open it against `main`. Say what changes for a user and how you checked it.
- The checks wait until a maintainer approves the run.
- Checks on a fork's pull request get no secrets, and nothing deploys from one.

## License

By contributing, you agree your work is released under the MIT license in [`LICENSE`](LICENSE).
