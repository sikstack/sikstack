# Security

Report a security hole privately, never in a public issue or pull request:

- on GitHub, **Report a vulnerability** on the repository's
  [Security page](https://github.com/sikstack/sikstack/security), or
- by mail to <info@sikstack.com>.

Say what is affected, the steps that show it, and what someone could do with it. Leave out real keys and other people's
data.

## In scope

- The plugin, on its newest release: `plugins/sikstack/` and its Antigravity build.
- The services in this repository: the API, the web app, the MCP server and the Listen runner.
- <https://sikstack.com>, and the published design pages on `sikstack.page`.

Test with your own account and your own data. Do not read or change anyone else's, and do not slow the service down for
others.

## Out of scope

- Older releases of the plugin: update first, then check again.
- Holes in Claude Code, Antigravity, GitHub or another project we depend on: report those to that project. Tell us too
  when the way sikstack uses it is what makes the hole reachable.
