# Scratch: one removable form

Everything throwaway made outside the product tree (a scratch install, a plugin copy, a clone, a probe's repo, a draft) lives in one detached worktree, so one git command removes it all, on a host that denies `rm -rf` too.

1. **Make it.** `mktemp -d "${TMPDIR:-/tmp}/sikstack-<P>-XXXXXX"` prints `<dir>` (`<P>`: the phase id; outside a phase, a word for the job, as `sikstack-explain-XXXXXX`). Then `git -C <repo> worktree add --detach --no-checkout <dir>`, `<repo>` one of the phase's repos; with a `<ref>` and no `--no-checkout` when you need that commit's files. No variable outlives a call: write the printed path out in the later ones, or the guard refuses the remove as a path it cannot read.
2. **Work inside it, never at its top.** `<dir>` shares the repo's git dir (`info/exclude`, stash, refs, hooks), and a `sikstack init` at its top would find the real repo and write to its default checkout. So each install (`git init <dir>/<name>`, then `sikstack init` there), clone (`git clone <src> <dir>/<name>`) and plugin copy (`cp -R <plugin> <dir>/<name>`) gets its own subfolder.
3. **Remove it** with `git -C <repo> worktree remove --force <dir>`, after a failed run too: it deletes the folder and everything in it, nested repos included. No `rm`. Name one you could not remove in your verdict; `sikstack close <P>` sweeps the phase's leftovers.

**One exception, the output folder of a code reader, an audit or a cross-review:** a plain folder, no worktree, one each, made with `mktemp -d "${TMPDIR:-/tmp}/sikstack-read-XXXXXX"`. In a phase `sikstack-adapter keep-read` deletes it once its content is kept; outside one, `rm -r <folder>` once the operator has decided on the findings.
