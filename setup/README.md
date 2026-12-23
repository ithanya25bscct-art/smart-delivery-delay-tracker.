# Project Template

Reusable Flutter project template with four top-level folders, an agent commit-progression
skill, a Windows keylogger, a changelog, and a ready-to-paste build prompt.

## Folder contract

| Folder | Purpose |
|---|---|
| `assets/` | Screenshots in `assets/screenshots/` for README, changelog and store listings. |
| `setup/` | Template scaffolding: `.agents/` (commit agent), `keylogger/`, `AGENTS.md`, `COMMIT_COMMAND.md`, this README. |
| `apk/` | Release APKs copied here after `flutter build apk --release`. Generated, never hand-edited. |
| `Source-Code/` | The Flutter application. All `flutter` commands run from inside this folder. |

## Quick start (for a new project)

1. Copy the four folders into the new repository.
2. Open your AI chat, add/select an agent or model, then paste the block in `PROMPT.md`,
   filling in **app name**, **statement** and **outcome**.
3. The agent scaffolds the Flutter app in `Source-Code/`, verifies analyze/test/build, copies the APK
   into `apk/`, activates the commit agent, and reports the keylogger status.

## The commit agent

`setup/.agents/skills/commit-progression-changelog-builder/` contains `SKILL.md` and
`scripts/update_changelog.py`. Workflow per commit:

1. You stage files and the agent asks for a commit message.
2. Primary commit with your message.
3. A progression entry (2-3 line Progression Summary + 2-3 line Keylogger Report) is prepended
   to `CHANGELOG.md` and committed separately as `docs(changelog): record progression for <hash>`.
4. Both commits are pushed to `origin`.

There is exactly **one** copy of the agent and keylogger, both inside `setup/`. Do not copy
them to the repository root. OpenCode only auto-discovers `.agents/` at the root, so wire the
nested skill up with a single `opencode.json` at the project root:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "skills": ["./setup/.agents/skills"],
  "instructions": ["setup/AGENTS.md"],
  "commands": {
    "commit": {
      "description": "Commit staged files with the progression CHANGELOG workflow and push to origin",
      "template": "{file:setup/COMMIT_COMMAND.md}"
    }
  }
}
```

`/commit` is defined by that config and reads its prompt text from `setup/COMMIT_COMMAND.md`
(skills alone never appear in the `/` menu).

Helper script (run from the repository root):

```powershell
python setup/.agents/skills/commit-progression-changelog-builder/scripts/update_changelog.py `
  --changelog CHANGELOG.md --from-git `
  --keylog-dir setup/keylogger/Windows/logs `
  --summary "<3-4 line summary>" `
  --keylog-comparison "<3-4 line keylogger report>" `
  --auto-commit --auto-push
```

## The keylogger

`setup/keylogger/Windows/klog_main.cpp` is a low-level Windows keyboard hook. It is **source only** —
there is no compiled binary in this template.

```powershell
cd setup\keylogger\Windows
.\build.ps1     # compiles klog.exe (needs Visual Studio Build Tools, C++ workload)
.\run.ps1       # starts it in the background, working directory set correctly
.\check.ps1     # reports BUILT / RUNNING / LOGGING
```

It writes `logs\YYYY-MM-DD__HH-MM-SS.log`, which the commit agent reads for the Keylogger
Report. If `cl.exe` is unavailable the build script says so plainly; the commit agent then
records "No keylogger log recorded for this session" instead of inventing content.

## Root `.gitignore`

`*.log` is ignored, so session logs stay local; `setup/keylogger/Windows/logs/.gitkeep` keeps
the directory in the repository. `android/local.properties` is machine-specific and ignored.
