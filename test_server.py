"""훅. 모두 임시 폴더에서 돈다."""
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.fixture
def env(tmp_path):
    repo, vault = tmp_path / "repo", tmp_path / "vault"
    repo.mkdir()
    return repo, vault


def hook(env, event, **data):
    repo, vault = env
    tmp = repo.parent / "tmp"
    tmp.mkdir(exist_ok=True)
    r = subprocess.run([sys.executable, HERE / "hook.py", "--vault", vault, "--project", "버스 게임"],
                       env={**os.environ, "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp)},
                       input=json.dumps({"hook_event_name": event, "session_id": "s", **data}).encode(), capture_output=True)
    assert r.returncode == 0, r.stderr.decode()
    return json.loads(r.stdout) if r.stdout.strip() else {}


def test_hook_guards_and_never_keeps_my_words(env):
    repo, vault = env
    out = hook(env, "PreToolUse", tool_name="Write", tool_input={"file_path": str(vault / "a.md")})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    for event in ("SessionStart", "SubagentStart", "UserPromptSubmit", "Stop"):
        assert hook(env, event, prompt="비밀 이야기", agent_type="화면", cwd=str(repo)) == {}
    assert not vault.exists()                                                 # 기록이 없으면 아무것도 만들지 않는다
    assert not any("비밀" in p.read_text(encoding="utf-8") for p in (env[0].parent / "tmp").rglob("*") if p.is_file())


# ---------- 전체 틀과 담당별 기억 ----------
def told(out, event):
    assert out["hookSpecificOutput"]["hookEventName"] == event
    return out["hookSpecificOutput"]["additionalContext"]


@pytest.fixture
def filled(env):
    from store import Store
    s, p = Store(env[1]), "버스 게임"
    s.save("프로젝트", p, "정류장을 잇는 게임", "")
    old = s.save("결정", "직접 그리기", "지도를 손으로 그린다", "본문", p, area="화면")
    new = s.save("결정", "공공데이터", "지도는 공공데이터로 한다", "본문", p, area="화면", rels={old: "대체"})
    bug = s.save("문제", "느린 저장", "저장이 4초 걸린다", "본문", p, area="서버")
    s.save("문제", "깨진 글씨", "노선 이름이 깨진다", "본문", p, area="화면")
    s.save("작업", "묶어서 저장", "0.3초로 줄였다", "본문", p, area="서버", rels={bug: "해결", new: "이유"})
    s.save("작업", "정류장 표시", "정류장을 점으로 찍었다", "본문", p, area="화면")
    s.save("작업", "남의 일", "다른 프로젝트의 일", "본문", "다른 앱", area="화면")
    return s


def test_new_session_gets_the_whole_picture(env, filled):
    for source in ("startup", "compact"):
        text = told(hook(env, "SessionStart", source=source), "SessionStart")
        assert "버스 게임: 정류장을 잇는 게임" in text and "화면 4, 서버 2" in text
        assert "정류장 표시" in text and "묶어서 저장" in text and "DEC-002" in text
        assert "직접 그리기" not in text and "느린 저장" not in text              # 바뀐 결정과 풀린 문제는 넣지 않는다
        assert "깨진 글씨" in text and "남의 일" not in text and "search_notes" in text
        made = datetime.datetime.fromisoformat(filled.meta("TASK-002")["created"]).astimezone()
        assert f"({made.date()})" in text                                         # 언제 이야기인지 이 컴퓨터의 날짜로 알 수 있다


def test_my_latest_requests_are_told_in_my_words(env, filled):
    p = "버스 게임"
    for i in range(4):
        filled.save("요청", f"요청 {i}", f"정리한 뜻 {i}", "", p, quote=f"이거 {i}번 고쳐줘잉")
    filled.save("요청", "바꾼 말", "뜻", "", p, quote="아니 그거 말고", rels={"ASK-004": "대체"})
    text = told(hook(env, "SessionStart", source="startup"), "SessionStart")
    assert "아니 그거 말고" in text and "이거 2번 고쳐줘잉" in text and "이거 1번 고쳐줘잉" in text
    assert "이거 3번" not in text and "이거 0번" not in text                     # 바뀐 말과 오래된 말은 넣지 않는다


def test_agent_also_gets_what_the_whole_project_shares(env, filled):
    p = "버스 게임"
    old = filled.save("결정", "옛 공통", "예전 것", "", p)
    filled.save("결정", "의존성 허락", "새 의존성은 허락받는다", "", p, rels={old: "대체"})
    filled.save("요청", "한국어", "한국어로 답한다", "", p, quote="한국어로 말해")
    filled.save("요청", "버튼", "버튼을 키운다", "", p, area="화면", quote="버튼이 너무 작아")
    filled.save("요청", "빠르게", "저장을 줄인다", "", p, area="서버", quote="저장 왜이렇게 느려")
    text = told(hook(env, "SubagentStart", agent_id="a", agent_type="server 서버"), "SubagentStart")
    assert "의존성 허락" in text and "한국어로 말해" in text and "저장 왜이렇게 느려" in text and "묶어서 저장" in text
    assert "옛 공통" not in text and "버튼이" not in text and "공공데이터" not in text and len(text) <= 900


def test_my_words_are_the_last_to_be_cut(env, filled):
    for i in range(12):
        for kind in ("결정", "문제", "작업"):
            for area in ("서버", ""):
                filled.save(kind, f"{area}{kind}의 꽤 길게 적은 제목 {i}", "가" * 110, "", "버스 게임", area=area)
    for i in range(3):
        filled.save("요청", f"요청 {i}", "뜻", "", "버스 게임", quote=f"이거 {i}번 고쳐줘잉 " + "나" * 60)
    for event, name in (("SessionStart", ""), ("SubagentStart", "서버"), ("SubagentStart", "general-purpose")):
        text = told(hook(env, event, agent_id="a", agent_type=name), event)
        rows = [l for l in text.splitlines() if l.startswith("- ")]
        assert len(text) <= 900 and "이거 2번" in text, name
        assert len(text) <= 500 or all(f"이거 {i}번" in text for i in (1, 2)), name
        assert "ISSUE" in text and "DEC" in text and "TASK" in text and len(rows) >= 4, name


def test_whole_picture_stays_short(env, filled):
    for i in range(40):
        filled.save("결정", f"아주 긴 결정의 제목이 여기에 있다 {i}", "가" * 120, "본문", "버스 게임", area=f"담당 이름 {i}")
    text = told(hook(env, "SessionStart", source="startup"), "SessionStart")
    assert len(text) <= 900 and "search_notes" in text and "외 " in text          # 줄인 것은 몇 개인지 알린다


def test_agent_gets_only_its_own_area(env, filled):
    for name in ("서버", "서버-개발자", " 서 버"):
        text = told(hook(env, "SubagentStart", agent_id="a", agent_type=name), "SubagentStart")
        assert "담당: 서버" in text and "묶어서 저장" in text and "정류장 표시" not in text and "깨진 글씨" not in text
    text = told(hook(env, "SubagentStart", agent_id="a", agent_type="general-purpose"), "SubagentStart")
    assert "화면 4, 서버 2" in text and len(text) <= 500


# ---------- 저장을 빠뜨렸을 때 ----------
def edited(env, **more):
    return hook(env, "PostToolUse", tool_name="Edit", tool_input={"file_path": "a.py"}, **more)


def saved_note(env, answer="저장됨: TASK-009", **more):
    return hook(env, "PostToolUse", tool_name="mcp__goal-memory__save_note", tool_response=[{"type": "text", "text": answer}], **more)


def test_missing_note_is_told_once(env, filled):
    at = dict(cwd=str(env[0]))
    assert hook(env, "Stop", **at) == {}                                      # 바뀐 파일이 없다
    edited(env, **at)
    assert "save_note" in told(hook(env, "Stop", **at), "Stop")
    assert hook(env, "Stop", stop_hook_active=True, **at) == {} and hook(env, "Stop", **at) == {}
    edited(env, **at)
    assert hook(env, "Stop", **at) == {}                                      # 알린 뒤에는 저장할 때까지 다시 묻지 않는다
    saved_note(env, **at)
    assert hook(env, "Stop", **at) == {}
    edited(env, **at)
    saved_note(env, "거부됨: 같은 제목이 이미 있습니다", **at)
    assert told(hook(env, "Stop", **at), "Stop")
    assert hook(env, "Stop", session_id="다른 세션", **at) == {}


def test_agents_are_never_held_at_the_end(env, filled):
    """끝난 에이전트를 붙잡으면 마지막 말이 바뀌어 원래 보고가 사라진다. 시작할 때 알리고, 빠뜨린 것은 본 세션에 묻는다."""
    a = dict(agent_id="a1", agent_type="서버", cwd=str(env[0]))
    assert "마치기 전에" in told(hook(env, "SubagentStart", **a), "SubagentStart")
    edited(env, **a)
    assert hook(env, "SubagentStop", **a) == {}
    assert "save_note" in told(hook(env, "Stop", cwd=str(env[0])), "Stop")
    edited(env, session_id="t", **a)
    saved_note(env, session_id="t", **{**a, "agent_id": "a2"})
    assert hook(env, "Stop", session_id="t", cwd=str(env[0])) == {}


def test_changes_made_by_commands_are_seen(env, filled):
    """AI는 파일을 명령으로도 고친다. 저장소의 상태가 시작할 때와 다르면 바뀐 것이다."""
    repo = env[0]
    git = lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
    git("init")
    (repo / "a.py").write_text("1")
    (repo / "b.py").write_text("사용자가 고치던 것")
    git("add", "a.py")
    git("commit", "-m", "x")
    at = dict(cwd=str(repo))
    hook(env, "SessionStart", source="startup", **at)
    assert hook(env, "Stop", **at) == {}
    (repo / "a.py").write_text("22")
    hook(env, "SessionStart", source="compact", **at)                         # 압축은 새 시작이 아니다
    assert told(hook(env, "Stop", **at), "Stop")
    saved_note(env, **at)
    assert hook(env, "Stop", **at) == {}
    (repo / "a.py").write_text("333")
    git("commit", "-am", "y")
    assert told(hook(env, "Stop", **at), "Stop")


@pytest.fixture
def denied(env):
    import hook as h
    _, vault = env
    return lambda **i: h.forbidden(i, vault.resolve())


def test_vault_is_closed_however_the_path_is_written(env, denied):
    _, vault = env
    slash = vault.resolve().as_posix()
    paths = [slash, slash.replace("/", "\\"), slash.replace("/", "\\\\"), slash + "/앱/a.md"]
    if sys.platform == "win32":
        paths += [slash.upper(), "/" + slash[0].lower() + slash[2:]]           # Git Bash의 /c/...
    for path in paths:
        assert denied(command=f'cat "{path}"'), path
    assert denied(file_path=str(vault / "앱" / "a.md")) and denied(file_path=slash + "/앱/a.md")
    assert not denied(file_path=str(vault.parent / "repo" / "calc.py"))


def test_home_shortcuts_to_the_vault_are_closed():
    import hook as h
    vault = Path.home() / "goal-memory-vault"
    for path in ("~/goal-memory-vault", "$HOME/goal-memory-vault", "${HOME}/goal-memory-vault/a.md",
                 "$env:USERPROFILE\\goal-memory-vault", "%USERPROFILE%\\goal-memory-vault"):
        assert h.forbidden({"command": f"type {path}"}, vault), path
    assert not h.forbidden({"command": "ls ~/projects"}, vault)


def test_only_a_person_imports(denied):
    for command in ("python transfer.py import notes.json", "python -m transfer --prefer file import notes.json"):
        assert denied(command=command), command
    for command in ("grep -n import transfer.py", "python transfer.py export notes.json",
                    "python -m pytest test_transfer.py", "python manage.py tasks"):
        assert not denied(command=command), command
