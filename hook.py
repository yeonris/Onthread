"""Claude Code hooks. Event JSON comes in on stdin. An error does not block work and only goes to stderr.

- At session start and right after compaction: add the project outline. A subagent gets only the memory of its area.
- When work ends: remind once if files changed but no note was saved. Subagents are not held, because that changes their last message and the report is lost.
- Before a tool runs: stop the AI from editing the note folder directly.
The user's messages are neither read nor written down. Checking the scope of work is left to the DevGraph hooks."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOME = r"(?:~|\$home|\$\{home\}|\$env:userprofile|\$\{env:userprofile\}|%userprofile%)"
PERSON_ONLY = r"\btransfer(?:\.py)?[\"']?\s+(?:-\S+\s+\S+\s+)*import\b"


def flat(path):
    """Make paths equal however they are written (\\, /, doubled separators)."""
    text = re.sub(r"[\\/]+", "/", str(path))
    return text.lower() if sys.platform == "win32" else text


def forbidden(tool, vault):
    """The reason if it must be blocked, otherwise empty."""
    path, command = tool.get("file_path") or tool.get("notebook_path"), tool.get("command", "")
    if path and Path(path).resolve().is_relative_to(vault):
        return "The note folder can only be changed with the goal-memory tools."
    if re.search(PERSON_ONLY, command, re.S):
        return "Imports are run by the user in a terminal."
    text, full = flat(command), flat(vault)
    places = [re.escape(full)]
    if re.match("[a-z]:/", full):
        places.append(re.escape(f"/{full[0]}{full[2:]}"))              # /c/... in Git Bash
    if vault.is_relative_to(Path.home()):
        places.append("(?i:" + HOME + ")" + re.escape(full[len(flat(Path.home())):]))
    return "The note folder can only be used through the goal-memory tools." if re.search("|".join(places), text) else ""


# ---------- was something left unsaved ----------
KEEP = 7 * 24 * 3600               # how long session marker files are kept, in seconds
MISSING = ("Files changed, but no note was saved. If the next session should know about a request, finished work, a decision or an issue, "
           "save it with save_note (area for the field, links for the reason or the issue solved). If there is nothing to keep, just finish.")


class Marks:
    """A temp file per session that says whether files changed. Its name and content hold no conversation or path."""
    def __init__(self, session):
        self.dir = Path(tempfile.gettempdir()) / "goal-memory"
        self.path = self.dir / (hashlib.sha256(str(session).encode()).hexdigest()[:24] + ".json")
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def set(self, **values):
        self.dir.mkdir(exist_ok=True)
        self.data.update(values)
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(self.data), encoding="utf-8")
        os.replace(tmp, self.path)

    def clean(self):
        for f in self.dir.glob("*.json"):
            if f.stat().st_mtime < time.time() - KEEP:
                f.unlink(missing_ok=True)


def state_of(folder):
    """A digest of the repository's current state. Also notices commits and files edited by commands. Empty outside a git repository."""
    def git(*args):
        return subprocess.run(["git", "--no-optional-locks", "-C", folder, *args], capture_output=True, timeout=10)
    try:
        top, files = git("rev-parse", "--show-toplevel"), git("status", "--porcelain", "-z", "-uall")
        if top.returncode or files.returncode:
            return ""
        seen, root = [git("rev-parse", "HEAD").stdout, files.stdout], Path(os.fsdecode(top.stdout.strip()))
        for entry in files.stdout.split(b"\0")[:2000]:
            try:
                st = (root / os.fsdecode(entry[3:])).stat()
                seen.append(f"{st.st_size} {st.st_mtime_ns}".encode())
            except (OSError, ValueError):
                pass
        return hashlib.sha256(b"\0".join(seen)).hexdigest()
    except (OSError, subprocess.SubprocessError):
        return ""


def after_tool(data, marks, folder):
    if "goal-memory" not in data.get("tool_name", ""):
        marks.set(edited=True)
    elif re.search(r"(?:Saved|Updated): [A-Z]+-\d", json.dumps(data.get("tool_response"), ensure_ascii=False)):
        marks.set(edited=False, told=False, state=state_of(folder))


def missing(data, marks, folder):
    """True if a reminder is due. After one, there are no more until a note is saved."""
    if data.get("stop_hook_active") or marks.data.get("told"):
        return False
    now, before = state_of(folder), marks.data.get("state")
    if before is None:
        marks.set(state=now)
    changed = marks.data.get("edited", False) or bool(before and now and before != now)
    if changed:
        marks.set(told=True)
    return changed


def say(event, **values):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **values}}, ensure_ascii=False))


def main(data, a):
    event, vault = data["hook_event_name"], Path(a.vault).expanduser().resolve()
    if event == "PreToolUse":
        reason = forbidden(data.get("tool_input", {}), vault)
        if reason:
            say(event, permissionDecision="deny", permissionDecisionReason=reason)
        return
    if not vault.is_dir():                       # no notes yet. The server creates the folder
        return
    folder = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or "."
    marks = Marks(data.get("session_id"))
    if event == "PostToolUse":
        after_tool(data, marks, folder)
    elif event == "Stop":
        if missing(data, marks, folder):
            say(event, additionalContext=MISSING)
    elif event in ("SessionStart", "SubagentStart"):
        if event == "SessionStart" and "state" not in marks.data:
            marks.clean()
            marks.set(state=state_of(folder))
        if a.project:
            from brief import brief              # hooks that run on every tool use never open the notes
            from store import Store
            text = brief(Store(vault), a.project, (data.get("agent_type") or "?") if event == "SubagentStart" else "")
            if text:
                say(event, additionalContext=text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", required=True)
    ap.add_argument("--project", default="")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        main(json.loads(sys.stdin.buffer.read().decode("utf-8")), ap.parse_known_args()[0])   # ignore other values from earlier settings
    except Exception as e:
        print(f"goal-memory hook error: {e}", file=sys.stderr)
        sys.exit(1)
