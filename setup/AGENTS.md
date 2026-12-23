# AGENTS.md

## Commit workflow — required for every commit

Every commit in this repository **must** use the
[`commit-progression-changelog-builder`](setup/.agents/skills/commit-progression-changelog-builder/SKILL.md)
skill:

> `setup/.agents/skills/commit-progression-changelog-builder/SKILL.md`

For each commit:

1. **Ask me for the commit message** before committing anything.
2. Commit the files already staged (do not stage files on your own).
3. **Prepend the progression entry to `CHANGELOG.md`** (3–4 line Progression Summary plus
   3–4 line Keylogger Report).
4. Commit `CHANGELOG.md` **separately** as `docs(changelog): record progression for <hash>`.
5. **Push both commits to `origin`.**

The agent lives only in `setup/` — there is no root `.agents/` or `keylogger/` copy. The single
root `opencode.json` wires it up: `skills` points at `./setup/.agents/skills`, `instructions`
loads this file, and `commands.commit` defines `/commit` from `setup/COMMIT_COMMAND.md`.

Keylogger sessions live in `setup/keylogger/Windows/logs/`; the newest `.log` supplies the
Keylogger Report. The bundled helper is
`setup/.agents/skills/commit-progression-changelog-builder/scripts/update_changelog.py`
(`--from-git --summary "..." --keylog-comparison "..." --auto-commit --auto-push`, with
`--keylog-dir setup/keylogger/Windows/logs` if needed).

Never force-push. Never commit secrets or `android/local.properties`.
