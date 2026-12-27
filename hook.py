"""Claude Code 훅. stdin으로 이벤트 JSON을 받는다. 오류가 나면 작업을 막지 않고 stderr에만 남긴다.

- 세션 시작과 압축 직후: 프로젝트의 전체 틀을 넣는다. 하위 에이전트에는 맡은 담당의 기억만 넣는다.
- 일이 끝날 때: 파일이 바뀌었는데 저장한 노트가 없으면 한 번 알린다. 하위 에이전트는 붙잡지 않는다. 마지막 말이 바뀌어 보고가 사라진다.
- 도구를 쓰기 전: 노트 폴더를 AI가 직접 고치지 못하게 막는다.
사용자의 메시지는 읽지도 적지도 않는다. 작업 범위 검사는 DevGraph의 훅이 맡는다."""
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
    """경로를 쓰는 방식(\\, /, 겹친 구분자)이 달라도 같게 만든다."""
    text = re.sub(r"[\\/]+", "/", str(path))
    return text.lower() if sys.platform == "win32" else text


def forbidden(tool, vault):
    """막아야 하면 이유, 아니면 빈칸."""
    path, command = tool.get("file_path") or tool.get("notebook_path"), tool.get("command", "")
    if path and Path(path).resolve().is_relative_to(vault):
        return "The note folder can only be changed with the goal-memory tools."
    if re.search(PERSON_ONLY, command, re.S):
        return "Imports are run by the user in a terminal."
    text, full = flat(command), flat(vault)
    places = [re.escape(full)]
    if re.match("[a-z]:/", full):
        places.append(re.escape(f"/{full[0]}{full[2:]}"))              # Git Bash의 /c/...
    if vault.is_relative_to(Path.home()):
        places.append("(?i:" + HOME + ")" + re.escape(full[len(flat(Path.home())):]))
    return "The note folder can only be used through the goal-memory tools." if re.search("|".join(places), text) else ""


# ---------- 저장을 빠뜨렸는지 ----------
KEEP = 7 * 24 * 3600               # 세션 표시 파일을 두는 시간(초)
MISSING = ("Files changed, but no note was saved. If the next session should know about a request, finished work, a decision or an issue, "
           "save it with save_note (area for the field, links for the reason or the issue solved). If there is nothing to keep, just finish.")


class Marks:
    """세션마다 바뀐 파일이 있는지 적는 임시 파일. 이름과 내용에 대화나 경로를 남기지 않는다."""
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
    """저장소의 지금 상태를 나타내는 지문. 명령으로 고친 파일과 커밋도 알아챈다. git 저장소가 아니면 빈칸."""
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
    """알려야 하면 True. 한 번 알린 뒤에는 노트를 저장할 때까지 다시 알리지 않는다."""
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
    if not vault.is_dir():                       # 아직 기록이 없다. 폴더는 서버가 만든다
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
            from brief import brief              # 도구를 쓸 때마다 도는 훅은 기록을 열지 않는다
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
        main(json.loads(sys.stdin.buffer.read().decode("utf-8")), ap.parse_known_args()[0])   # 예전 설정의 다른 값은 무시
    except Exception as e:
        print(f"goal-memory hook error: {e}", file=sys.stderr)
        sys.exit(1)
