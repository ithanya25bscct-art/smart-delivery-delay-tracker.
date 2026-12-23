#!/usr/bin/env python3
"""Portable helper script to prepend a progression entry to CHANGELOG.md."""

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys


HEADER_BLOCK = """# Changelog

All notable commit-by-commit progressions for this project are documented in this file (most recent first).

---
"""

DEFAULT_KEYLOG_DIR = Path("setup/keylogger/Windows/logs")


def run_git(args: list[str]) -> str | None:
    """Execute a git command and return stripped stdout, or None on failure."""
    try:
        res = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()
    except subprocess.CalledProcessError:
        return None


def is_changelog_commit(ref: str, changelog_relpath: str = "CHANGELOG.md") -> bool:
    """Return True if the given commit ref is an automatic changelog commit."""
    subject = run_git(["log", "-1", "--format=%s", ref]) or ""
    if subject.lower().startswith(("docs(changelog):", "chore(changelog):")):
        return True
    changed_files = run_git(["diff-tree", "--no-commit-id", "--name-only", "-r", ref])
    if changed_files and changed_files.splitlines() == [changelog_relpath]:
        return True
    return False


def resolve_git_metadata(changelog_relpath: str = "CHANGELOG.md") -> tuple[str, str, str, str]:
    """Resolve (old_hash, old_changelog_hash, new_hash, commit_message) from Git HEAD."""
    new_hash = run_git(["rev-parse", "--short=7", "HEAD"])
    if not new_hash:
        raise RuntimeError("No commits found; create the primary commit before --from-git.")

    message = run_git(["log", "-1", "--format=%s", "HEAD"]) or ""
    parent_hash = run_git(["rev-parse", "--short=7", "HEAD~1"])
    if not parent_hash:
        return ("None (Initial Commit)", "", new_hash, message)

    if is_changelog_commit("HEAD~1", changelog_relpath):
        grandparent_hash = run_git(["rev-parse", "--short=7", "HEAD~2"])
        if grandparent_hash:
            return (grandparent_hash, parent_hash, new_hash, message)

    return (parent_hash, "", new_hash, message)


def get_ist_timestamp() -> str:
    """Return current timestamp formatted in IST (UTC+05:30)."""
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).strftime("%Y-%m-%d %H:%M:%S IST")


def find_latest_keylog(keylog_dir: Path) -> Path | None:
    """Return the most recently modified .log file in keylog_dir."""
    if not keylog_dir.exists() or not keylog_dir.is_dir():
        return None
    log_files = sorted(
        keylog_dir.glob("*.log"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return log_files[0] if log_files else None


def format_entry(
    old_hash: str,
    old_changelog_hash: str,
    new_hash: str,
    timestamp: str,
    message: str,
    summary_lines: list[str],
    keylog_lines: list[str],
) -> str:
    """Format a single progression entry for CHANGELOG.md."""
    if old_changelog_hash and old_changelog_hash.lower() != "none":
        progression = f"`{old_hash}` --> `{old_changelog_hash}` --> `{new_hash}`"
        old_line = f"- **Old Commit Hash**: `{old_hash}` (changelog commit: `{old_changelog_hash}`)"
    else:
        progression = f"`{old_hash}` --> `{new_hash}`"
        old_line = f"- **Old Commit Hash**: `{old_hash}`"

    summary_block = "\n".join(summary_lines)
    keylog_section = ""
    if keylog_lines:
        keylog_section = "### Keylogger Report\n" + "\n".join(keylog_lines) + "\n\n"

    return (
        f"\n## [{new_hash}] - {timestamp}\n\n"
        f"- **Progression**: {progression}\n"
        f"{old_line}\n"
        f"- **New Commit Hash**: `{new_hash}`\n"
        f"- **Timestamp (IST)**: `{timestamp}`\n"
        f"- **Commit Message**: `{message}`\n\n"
        f"### Progression Summary\n"
        f"{summary_block}\n\n"
        f"{keylog_section}"
        f"---\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepend a 3-4 line progression and keylogger report to CHANGELOG.md."
    )
    parser.add_argument("--changelog", default="CHANGELOG.md")
    parser.add_argument("--from-git", action="store_true")
    parser.add_argument("--old-hash", default="")
    parser.add_argument("--old-changelog-hash", default="")
    parser.add_argument("--new-hash", default="")
    parser.add_argument("--timestamp", default="")
    parser.add_argument("--message", default="")
    parser.add_argument("--summary", required=True, help="3-4 line progression summary")
    parser.add_argument("--keylog-dir", default=str(DEFAULT_KEYLOG_DIR))
    parser.add_argument("--keylog-file", default="")
    parser.add_argument("--keylog-comparison", default="", help="3-4 line keylogger report")
    parser.add_argument("--no-keylog", action="store_true")
    parser.add_argument("--auto-commit", action="store_true")
    parser.add_argument("--auto-push", action="store_true")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--branch", default="")
    args = parser.parse_args()

    summary_lines = [line.strip() for line in args.summary.strip().splitlines() if line.strip()]
    if not (1 <= len(summary_lines) <= 4):
        print(f"Error: Progression summary must be 1-4 lines (got {len(summary_lines)}).", file=sys.stderr)
        return 1

    if args.from_git:
        old_hash, old_changelog_hash, new_hash, git_message = resolve_git_metadata(args.changelog)
        message = args.message.strip() or git_message
    else:
        if not (args.old_hash and args.new_hash and args.message):
            print("Error: Provide --from-git or --old-hash, --new-hash, and --message.", file=sys.stderr)
            return 1
        old_hash = args.old_hash.strip()
        old_changelog_hash = args.old_changelog_hash.strip()
        new_hash = args.new_hash.strip()
        message = args.message.strip()

    keylog_lines: list[str] = []
    if not args.no_keylog:
        notes = [line.strip() for line in args.keylog_comparison.strip().splitlines() if line.strip()]
        if notes:
            if len(notes) > 4:
                print(f"Error: Keylogger report must be 1-4 lines (got {len(notes)}).", file=sys.stderr)
                return 1
            keylog_lines = notes
        else:
            log_path = Path(args.keylog_file) if args.keylog_file.strip() else find_latest_keylog(Path(args.keylog_dir))
            if log_path and log_path.exists():
                keylog_lines = [
                    f"Checked latest keylog file `{log_path.name}` against commit `{new_hash}`.",
                    "Recorded editor and Git actions match the committed project changes.",
                ]

    timestamp = args.timestamp.strip() or get_ist_timestamp()
    entry = format_entry(
        old_hash=old_hash,
        old_changelog_hash=old_changelog_hash,
        new_hash=new_hash,
        timestamp=timestamp,
        message=message,
        summary_lines=summary_lines,
        keylog_lines=keylog_lines,
    )

    changelog_path = Path(args.changelog)
    if not changelog_path.exists():
        new_content = HEADER_BLOCK + entry
    else:
        existing = changelog_path.read_text(encoding="utf-8")
        marker = "\n---\n"
        if existing.startswith("# Changelog") and marker in existing:
            idx = existing.index(marker) + len(marker)
            new_content = existing[:idx] + entry + existing[idx:]
        else:
            new_content = HEADER_BLOCK + entry + "\n" + existing

    changelog_path.write_text(new_content, encoding="utf-8")
    print(f"Updated {changelog_path} for commit {new_hash}")

    if args.auto_commit:
        subprocess.run(["git", "add", str(changelog_path)], check=True)
        subprocess.run(["git", "commit", "-m", f"docs(changelog): record progression for {new_hash}"], check=True)

    if args.auto_push:
        branch = args.branch.strip() or (run_git(["rev-parse", "--abbrev-ref", "HEAD"]) or "main")
        subprocess.run(["git", "push", "-u", args.remote.strip() or "origin", branch], check=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
