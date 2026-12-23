# 📱 Common Prompt — Build a Flutter Mobile App

> **Before pasting:** open your AI chat, **add the agent/model** you want to use, **select it**,
> then paste the block below. Fill in the five `<...>` lines and send.

---

```text
Build a mobile application with Flutter.

App name: <YOUR APP NAME>
Statement: <1-2 lines: what the app does, and who it is for>
Outcome: <1-2 lines: what "done" looks like when you open the app>
Template: <TEMPLATE REPO URL, or the folder path on this machine>
Working folder: Source-Code (the Flutter project lives and runs from here)

STANDING RULES - apply to every step below:
- COMMIT CHECKPOINT: after finishing a step, or after any change at all, list the changed files
  and propose a message:
      Commit these files?  Suggested: feat(ui): add dashboard screen
  Then wait for my reply. "yes" accepts the suggestion; any other text replaces it; "no" skips
  this checkpoint. Never stage, commit or push without my reply.
- Every commit goes through the commit agent (skill commit-progression-changelog-builder):
  primary commit with my message, then a separate docs(changelog): record progression for <hash>
  commit, then push to origin. That is 2 commits per checkpoint; do not skip the changelog commit.
- SCREENSHOT (Chrome): the app runs as `flutter run -d chrome --web-port=8080`. Keep Chrome
  focused and maximized, then capture and save to assets/screenshots/NN-short-name.png
  (01, 02, 03 ... in order):

      Add-Type -AssemblyName System.Windows.Forms,System.Drawing
      $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
      $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
      $g = [System.Drawing.Graphics]::FromImage($bmp)
      $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
      $bmp.Save("assets\screenshots\01-dashboard.png")

  Reference the file in that checkpoint's changelog entry. If the capture fails, write
  "screenshot not captured" - never fabricate one or reuse an older image.
- Ask before overwriting any existing file. Show real command output. If a tool is missing,
  say so plainly and continue with what is possible.
- Never commit secrets or android/local.properties. Never force-push.
  Never invent test results, screenshots or keylogger logs.

STEP 1 - Audit the template and take a baseline commit
  1. Print the repo tree for Source-Code/, apk/, assets/ and setup/ (files only, no build junk:
     .dart_tool/, build/, .idea/, *.iml, android/local.properties).
  2. Check tools: flutter --version, git --version, python --version, adb devices,
     and whether OpenCode is configured. Report a PASS / MISSING table.
  3. Check the agent wiring exists:
       setup/.agents/skills/commit-progression-changelog-builder/SKILL.md
       setup/AGENTS.md   setup/COMMIT_COMMAND.md   opencode.json
       setup/keylogger/Windows/logs/.gitkeep
  4. Check git: branch, remote origin, staged files, uncommitted changes.
  5. If anything is missing or uncommitted, report it. Then ask: "Commit these files?"
  Do not change any file in this step. Audit and report only.

STEP 2 - Implementation plan (show it before writing any code)
  1. Write IMPLEMENTATION_PLAN.md at the repo root containing:
     - Goal restated from Statement and Outcome
     - Screens (one line each) and the bottom navigation items
     - Data model and local persistence approach (offline-first)
     - Theme (Material 3, light + dark) and folder-by-folder file structure for lib/
     - Milestones M1 ... M6, each small enough to be one working, commit-ready increment
     - Which milestone produces which screenshot
     - Verification at each milestone (flutter analyze, flutter test)
     - Risks / open questions
  2. Print the plan in chat as a short table (milestone -> what it delivers).
  3. Wait for my approval. Do not write app code yet.
  4. Ask: "Commit these files?" (IMPLEMENTATION_PLAN.md)

STEP 3 - File structure and first push
  1. In Source-Code/: if empty, run
       flutter create . --project-name <your_app> --org com.example --platforms=android,web
  2. Create the folder/file skeleton from the plan (empty or stub files, compiling).
  3. Print the resulting lib/ tree and confirm it matches IMPLEMENTATION_PLAN.md.
  4. Git: confirm the `origin` remote. If there is none, STOP and ask me for the URL -
     never invent one. Then first push of master.
  5. Ask before pushing, and ask: "Commit these files?"

STEP 4 - Build the app, milestone by milestone, with commits and screenshots
  For each milestone M1 ... M6 from the plan:
    a. Implement it (Material 3, light + dark theme, bottom navigation, offline-first,
       no login unless the Statement needs one).
    b. Run flutter analyze -> 0 errors, and flutter test -> passes. Paste real output.
    c. Run the app and capture ONE real screenshot of the new working state into
       assets/screenshots/NN-short-name.png (next number in order).
    d. List what changed and ask: "Commit these files?" -> commit via the agent
       (2 commits: change + changelog with the screenshot referenced).
  Target: at least 20 commits in total by the end of Step 5, and 5-6 development screenshots.
  Rules for the count: never pad with empty or no-op commits to reach 20. If the app genuinely
  needs fewer, say so. If a milestone is too big for one commit, split it into two.

STEP 5 - Release artifacts and final report
  1. flutter analyze and flutter test one last time (real output).
  2. flutter build apk --release
     -> copy build/app/outputs/flutter-apk/app-release.apk to apk/<app_name>-1.0.0.apk
  3. flutter build appbundle --release
     -> copy build/app/outputs/bundle/release/app-release.aab to apk/<app_name>-1.0.0.aab
  4. Report the size of both files. Do NOT commit the .apk/.aab unless I say so - they are
     large build artifacts. Keep apk/README.md only.
  5. Keylogger check (Windows only - skip and say "unsupported on this OS" elsewhere):
     run setup\keylogger\Windows\check.ps1
       NOT BUILT   -> report that klog_main.cpp is source only and build.ps1 needs the
                      "Desktop development with C++" workload; do not fake it
       NOT RUNNING -> start it with run.ps1, then check again
       RUNNING + LOGGING -> confirm the newest file in setup/keylogger/Windows/logs/ is growing
  6. Ask: "Commit these files?" for the final state, then push.

FINAL REPORT - list for me:
  app name + package id, files created, commit count and hashes, screenshots saved,
  analyze/test results, APK path + size, AAB path + size, keylogger status, changelog entries.
```

---

## Folder roles

| Folder | Purpose |
|---|---|
| `Source-Code/` | The Flutter application. All `flutter` commands run from here. |
| `setup/` | Project scaffolding: the commit agent (`.agents/`), `AGENTS.md`, `COMMIT_COMMAND.md`, the keylogger. |
| `apk/` | Release `.apk` / `.aab` copied here at the end. Generated, never hand-edited. |
| `assets/` | Screenshots in `assets/screenshots/` — the 5–6 development images live here. |

## After the agent finishes

```powershell
cd Source-Code
flutter run -d chrome --web-port=8080     # quick preview
flutter run                                # on a connected Android device
```

The keylogger: `cd setup\keylogger\Windows` → `.\build.ps1` → `.\run.ps1` → `.\check.ps1`.
It writes `logs\YYYY-MM-DD__HH-MM-SS.log`, which the commit agent reads into the
**Keylogger Report** section of `CHANGELOG.md`.

## Where the 20+ commits come from

The workflow makes **2 commits per checkpoint** (change + `docs(changelog)`), so the plan has
exactly 10 checkpoints:

| Checkpoint | Commits |
|---|---|
| Step 1 — audit | 2 |
| Step 2 — implementation plan | 2 |
| Step 3 — structure + first push | 2 |
| M1 … M6 (6 milestones) | 12 |
| Step 5 — final | 2 |
| **Total** | **20** |

Six milestones also produce the six development screenshots in `assets/screenshots/`.

## Notes

- `Template:` is a placeholder on purpose — replace it with the repo URL or the local folder path
  on whichever machine you paste this.
- Screenshots capture the **whole primary screen**, so keep only Chrome visible before capturing.
- The `.apk` and `.aab` are built and reported but not committed unless you ask; a 50 MB+ binary
  in Git triggers GitHub's size warning.
- The keylogger is Windows-only (`.ps1` + MSVC). On another OS the agent reports it as
  unsupported instead of failing.
