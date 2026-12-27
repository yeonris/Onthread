"""MCP tools and hooks, with a real server running. Everything stays in temp folders."""
import asyncio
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


def setup(repo, vault):
    subprocess.run([sys.executable, HERE / "setup_project.py", "--repo", repo, "--project", "버스 게임", "--vault", vault], check=True)


def test_setup_connects_once_and_keeps_other_settings(env):
    repo, vault = env
    (repo / ".claude").mkdir()
    settings = repo / ".claude" / "settings.local.json"
    old = {"type": "command", "command": "python", "args": [str(HERE / "hook.py"), "--repo", "x"]}      # a hook added by an earlier version
    settings.write_text(json.dumps({"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}, {"hooks": [old]}],
                                                            "UserPromptSubmit": [{"hooks": [old]}]}}))
    server = {"command": "python", "args": [str(HERE / "server.py")]}                                    # the same server under an earlier name
    (repo / ".mcp.json").write_text(json.dumps({"mcpServers": {"earlier-name": server, "mine": {"command": "x"}}}))
    for _ in range(2):
        setup(repo, vault)
    assert set(json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]) == {"mine", "onthread"}
    saved = json.loads(settings.read_text(encoding="utf-8"))
    assert saved["model"] == "x" and len(saved["hooks"]["Stop"]) == 2           # the user's own hook stays
    assert set(saved["hooks"]) == {"SessionStart", "SubagentStart", "PreToolUse", "PostToolUse", "Stop"}   # no hook on messages
    start, = saved["hooks"]["SessionStart"]
    assert start["matcher"] == "startup|clear|compact"
    seen, = saved["hooks"]["PostToolUse"]
    assert {"Edit", "Write", "mcp__onthread__save_note", "mcp__onthread__update_note"} <= set(seen["matcher"].split("|"))
    guard, = saved["hooks"]["PreToolUse"]
    assert {"Bash", "PowerShell", "Edit", "Write"} <= set(guard["matcher"].split("|"))


@pytest.fixture
def talk(env):
    from mcp import StdioServerParameters
    from mcp.client.session import ClientSession
    from mcp.client.stdio import stdio_client
    repo, vault = env
    setup(repo, vault)
    conf = json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["onthread"]

    async def run(calls):
        async with stdio_client(StdioServerParameters(**conf)) as (r, w), ClientSession(r, w) as c:
            told = (await c.initialize()).instructions
            tools = {t.name for t in (await c.list_tools()).tools}
            return told, tools, [(await c.call_tool(n, a)).content[0].text for n, a in calls]
    return lambda *calls: asyncio.run(run(calls))


def test_messages_are_in_english():
    """No Korean in text shown to the AI or the terminal. Only the tables of old names and the labels written into old notes remain."""
    import ast
    import re

    import store
    import transfer
    old = {*store.KOREAN, store.OLD_STRAY, *transfer.OLD_PREFIX, *transfer.OLD_STATUS, *(v for l in transfer.OLD_STATUS.values() for v in l),
           *transfer.OLD_PARENT.values(), "완료 기준", "확인한 것", "예전 상태", "가", "힣", "[a-z0-9_]+|[가-힣]+"}
    for name in ("server", "brief", "hook", "setup_project", "store", "transfer", "bench/search_eval"):
        tree, notes = ast.parse((HERE / f"{name}.py").read_text(encoding="utf-8")), set()
        for n in ast.walk(tree):                                               # docstrings for people reading the code are never shown
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(n) and "mcp.tool" not in map(ast.unparse, (getattr(d, "func", d) for d in getattr(n, "decorator_list", []))):
                notes.add(id(n.body[0].value))
        seen = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in notes]
        assert [t for t in seen if re.search("[가-힣]", t) and t not in old] == [], name


def note(kind, title, **more):
    return "save_note", dict(type=kind, title=title, summary=f"{title} 요약", body="본문", **more)


def find(query, **more):
    return "search_notes", dict(query=query, **more)


def test_tools_are_only_for_memory(talk):
    told, tools, _ = talk()
    assert tools == {"save_note", "update_note", "search_notes", "open_note"}
    assert "only one topic" in told and "area" in told and "language the user writes in" in told and "replaces" in told and "DevGraph" in told


def test_topics_are_asked_for_and_limited(talk):
    *_, out = talk(note("idea", "상인"), note("idea", "전투", topics=["게임"]),
                   ("update_note", dict(id="IDEA-001", summary="b", body="c", topics=["게임", "LLM"])),
                   note("topic", "x"), note("area", "x"), note("record", "병원"),
                   note("record", "산책", topics=["건강", "운동", "생산성"]),
                   ("update_note", dict(id="NOTE-001", summary="b", body="c", topics=["건강", "운동", "생산성"])))
    assert "No topic" in out[0] and "게임" in out[1]                    # a missing topic is pointed out right away
    assert "게임, LLM" in out[2] and "NOTE-001" in out[5]
    assert all(o.startswith("Refused: ") for o in (out[3], out[4], out[6], out[7])) and "one topic" in out[6]


def test_new_area_names_are_shown_next_to_the_known_ones(talk):
    *_, out = talk(note("task", "정류장 표시", area="화면"), note("task", "버튼", area="화 면"), note("task", "글씨", area="UI"),
                   note("task", "빈 담당"), ("update_note", dict(id="TASK-003", summary="b", body="c", area="화면")))
    assert "Area: 화면" in out[0] and "New area" not in out[1]
    assert "New area: UI" in out[2] and "Existing areas: 화면" in out[2]
    assert "No area" in out[3] and "화면" in out[3]
    assert "Area: 화면" in out[4]
    assert "No topic" not in "".join(out)                              # with an area, no topic is asked for


def test_requests_keep_my_words(talk):
    told, _, out = talk(note("request", "지도 크게"), note("request", "지도 크게", quote="지도좀 크게해줘 답답해"),
                        note("decision", "지도 두 배", links=["reason:ASK-001"]), ("open_note", dict(id="ASK-001")), find("답답해"))
    assert out[0].startswith("Refused: ") and "quote" in out[0]
    assert "ASK-001" in out[1] and "shared" in out[1]                            # without an area, it says the note is shared
    assert "지도좀 크게해줘 답답해" in out[3] and "result: DEC-001 지도 두 배" in out[3] and "ASK-001" in out[4]
    assert "request" in told and "password" in told and "shared" in told


def test_talk_outside_the_project_is_kept_apart(talk):
    told, _, out = talk(note("record", "병원", project="Unsorted", topics=["건강"]), note("decision", "저녁마다 걷기", project="Unsorted"), find("걷기", project="버스 게임"))
    assert "Unsorted" in told and "area" not in out[1].lower() and out[1].startswith("Saved: ") and ("Refused" in out[2] or "No results" in out[2])


def test_search_tells_relations_and_what_is_in_force(talk):
    *_, out = talk(
        note("decision", "직접 그리기", area="화면"), note("decision", "공공데이터", area="화면", links=["replaces:DEC-001"], quote="그냥 공공데이타 쓰자"),
        note("issue", "느린 저장", area="서버"), note("task", "묶어서 저장", area="서버", links=["solves: ISSUE-001", "DEC-002"]),
        note("task", "x", links=["비슷함:DEC-001"]), note("task", "y", links=["DEC-099"]),
        ("update_note", dict(id="TASK-001", summary="b", body="c", links=["reason:DEC-002"])),
        find("그리기"), find("느린", project="버스 게임", area="서버"), find("느린", area="기획"), find("없는말"),
        ("open_note", dict(id="DEC-002")), ("open_note", dict(id="DEC-001")))
    assert out[4].startswith("Refused: ") and "reason, solves, replaces, follows" in out[4] and out[5].startswith("Refused: ")
    first, head, *linked = out[7].splitlines()
    assert first == "DEC-001 [decision] 직접 그리기: 직접 그리기 요약 → Replaced. In force now: DEC-002" and head == "Linked notes:"
    assert linked[0] == "DEC-002 [decision] 공공데이터: 공공데이터 요약 (DEC-001: newer version)"
    assert "TASK-001 [task] 묶어서 저장: b (ISSUE-001: solved by)" in out[8] and "Refused" in out[9] and "화면, 서버" in out[9]
    assert out[10].startswith("No results")
    assert "그냥 공공데이타 쓰자" in out[11] and "Area: 화면" in out[11]
    assert "earlier version: DEC-001 직접 그리기" in out[11] and "result: TASK-001 묶어서 저장" in out[11]
    assert "In force now: DEC-002" in out[12]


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
    assert not vault.exists()                                                 # with no notes, nothing is created
    assert not any("비밀" in p.read_text(encoding="utf-8") for p in (env[0].parent / "tmp").rglob("*") if p.is_file())


# ---------- the outline and the memory of an area ----------
def told(out, event):
    assert out["hookSpecificOutput"]["hookEventName"] == event
    return out["hookSpecificOutput"]["additionalContext"]


@pytest.fixture
def filled(env):
    from store import Store
    s, p = Store(env[1]), "버스 게임"
    s.save("project", p, "정류장을 잇는 게임", "")
    old = s.save("decision", "직접 그리기", "지도를 손으로 그린다", "본문", p, area="화면")
    new = s.save("decision", "공공데이터", "지도는 공공데이터로 한다", "본문", p, area="화면", rels={old: "replaces"})
    bug = s.save("issue", "느린 저장", "저장이 4초 걸린다", "본문", p, area="서버")
    s.save("issue", "깨진 글씨", "노선 이름이 깨진다", "본문", p, area="화면")
    s.save("task", "묶어서 저장", "0.3초로 줄였다", "본문", p, area="서버", rels={bug: "solves", new: "reason"})
    s.save("task", "정류장 표시", "정류장을 점으로 찍었다", "본문", p, area="화면")
    s.save("task", "남의 일", "다른 프로젝트의 일", "본문", "다른 앱", area="화면")
    return s


def test_new_session_gets_the_whole_picture(env, filled):
    for source in ("startup", "compact"):
        text = told(hook(env, "SessionStart", source=source), "SessionStart")
        assert "버스 게임: 정류장을 잇는 게임" in text and "화면 4, 서버 2" in text
        assert "정류장 표시" in text and "묶어서 저장" in text and "DEC-002" in text
        assert "직접 그리기" not in text and "느린 저장" not in text              # replaced decisions and solved issues are left out
        assert "깨진 글씨" in text and "남의 일" not in text and "search_notes" in text
        made = datetime.datetime.fromisoformat(filled.meta("TASK-002")["created"]).astimezone()
        assert f"({made.date()})" in text                                         # dated in this computer's time zone


def test_my_latest_requests_are_told_in_my_words(env, filled):
    p = "버스 게임"
    for i in range(4):
        filled.save("request", f"요청 {i}", f"정리한 뜻 {i}", "", p, quote=f"이거 {i}번 고쳐줘잉")
    filled.save("request", "바꾼 말", "뜻", "", p, quote="아니 그거 말고", rels={"ASK-004": "replaces"})
    text = told(hook(env, "SessionStart", source="startup"), "SessionStart")
    assert "아니 그거 말고" in text and "이거 2번 고쳐줘잉" in text and "이거 1번 고쳐줘잉" in text
    assert "이거 3번" not in text and "이거 0번" not in text                     # replaced and older requests are left out


def test_agent_also_gets_what_the_whole_project_shares(env, filled):
    p = "버스 게임"
    old = filled.save("decision", "옛 공통", "예전 것", "", p)
    filled.save("decision", "의존성 허락", "새 의존성은 허락받는다", "", p, rels={old: "replaces"})
    filled.save("request", "한국어", "한국어로 답한다", "", p, quote="한국어로 말해")
    filled.save("request", "버튼", "버튼을 키운다", "", p, area="화면", quote="버튼이 너무 작아")
    filled.save("request", "빠르게", "저장을 줄인다", "", p, area="서버", quote="저장 왜이렇게 느려")
    text = told(hook(env, "SubagentStart", agent_id="a", agent_type="server 서버"), "SubagentStart")
    assert "의존성 허락" in text and "한국어로 말해" in text and "저장 왜이렇게 느려" in text and "묶어서 저장" in text
    assert "옛 공통" not in text and "버튼이" not in text and "공공데이터" not in text and len(text) <= 900


def test_my_words_are_the_last_to_be_cut(env, filled):
    for i in range(12):
        for kind in ("decision", "issue", "task"):
            for area in ("서버", ""):
                filled.save(kind, f"{area}{kind}의 꽤 길게 적은 제목 {i}", "가" * 110, "", "버스 게임", area=area)
    for i in range(3):
        filled.save("request", f"요청 {i}", "뜻", "", "버스 게임", quote=f"이거 {i}번 고쳐줘잉 " + "나" * 60)
    for event, name in (("SessionStart", ""), ("SubagentStart", "서버"), ("SubagentStart", "general-purpose")):
        text = told(hook(env, event, agent_id="a", agent_type=name), event)
        rows = [l for l in text.splitlines() if l.startswith("- ")]
        assert len(text) <= 900 and "이거 2번" in text, name
        assert len(text) <= 500 or all(f"이거 {i}번" in text for i in (1, 2)), name
        assert "ISSUE" in text and "DEC" in text and "TASK" in text and len(rows) >= 4, name


def test_whole_picture_stays_short(env, filled):
    for i in range(40):
        filled.save("decision", f"아주 긴 결정의 제목이 여기에 있다 {i}", "가" * 120, "본문", "버스 게임", area=f"담당 이름 {i}")
    text = told(hook(env, "SessionStart", source="startup"), "SessionStart")
    assert len(text) <= 900 and "search_notes" in text and " more" in text          # says how many were cut


def test_agent_gets_only_its_own_area(env, filled):
    for name in ("서버", "서버-개발자", " 서 버"):
        text = told(hook(env, "SubagentStart", agent_id="a", agent_type=name), "SubagentStart")
        assert "Area: 서버" in text and "묶어서 저장" in text and "정류장 표시" not in text and "깨진 글씨" not in text
    text = told(hook(env, "SubagentStart", agent_id="a", agent_type="general-purpose"), "SubagentStart")
    assert "화면 4, 서버 2" in text and len(text) <= 500


# ---------- when nothing was saved ----------
def edited(env, **more):
    return hook(env, "PostToolUse", tool_name="Edit", tool_input={"file_path": "a.py"}, **more)


def saved_note(env, answer="Saved: TASK-009", **more):
    return hook(env, "PostToolUse", tool_name="mcp__onthread__save_note", tool_response=[{"type": "text", "text": answer}], **more)


def test_missing_note_is_told_once(env, filled):
    at = dict(cwd=str(env[0]))
    assert hook(env, "Stop", **at) == {}                                      # no file changed
    edited(env, **at)
    assert "save_note" in told(hook(env, "Stop", **at), "Stop")
    assert hook(env, "Stop", stop_hook_active=True, **at) == {} and hook(env, "Stop", **at) == {}
    edited(env, **at)
    assert hook(env, "Stop", **at) == {}                                      # after a reminder, no more until something is saved
    saved_note(env, **at)
    assert hook(env, "Stop", **at) == {}
    edited(env, **at)
    saved_note(env, "Refused: this title already exists: TASK-009", **at)
    assert told(hook(env, "Stop", **at), "Stop")
    assert hook(env, "Stop", session_id="다른 세션", **at) == {}


def test_agents_are_never_held_at_the_end(env, filled):
    """Holding a finished agent changes its last message and loses the real report. It is told at the start, and the main session is asked about what was missed."""
    a = dict(agent_id="a1", agent_type="서버", cwd=str(env[0]))
    assert "Before you finish" in told(hook(env, "SubagentStart", **a), "SubagentStart")
    edited(env, **a)
    assert hook(env, "SubagentStop", **a) == {}
    assert "save_note" in told(hook(env, "Stop", cwd=str(env[0])), "Stop")
    edited(env, session_id="t", **a)
    saved_note(env, session_id="t", **{**a, "agent_id": "a2"})
    assert hook(env, "Stop", session_id="t", cwd=str(env[0])) == {}


def test_changes_made_by_commands_are_seen(env, filled):
    """An AI also edits files with commands. If the repository differs from the start, something changed."""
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
    hook(env, "SessionStart", source="compact", **at)                         # compaction is not a new start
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
        paths += [slash.upper(), "/" + slash[0].lower() + slash[2:]]           # /c/... in Git Bash
    for path in paths:
        assert denied(command=f'cat "{path}"'), path
    assert denied(file_path=str(vault / "앱" / "a.md")) and denied(file_path=slash + "/앱/a.md")
    assert not denied(file_path=str(vault.parent / "repo" / "calc.py"))


def test_home_shortcuts_to_the_vault_are_closed():
    import hook as h
    vault = Path.home() / "onthread-vault"
    for path in ("~/onthread-vault", "$HOME/onthread-vault", "${HOME}/onthread-vault/a.md",
                 "$env:USERPROFILE\\onthread-vault", "%USERPROFILE%\\onthread-vault"):
        assert h.forbidden({"command": f"type {path}"}, vault), path
    assert not h.forbidden({"command": "ls ~/projects"}, vault)


def test_only_a_person_imports(denied):
    for command in ("python transfer.py import notes.json", "python -m transfer --prefer file import notes.json"):
        assert denied(command=command), command
    for command in ("grep -n import transfer.py", "python transfer.py export notes.json",
                    "python -m pytest test_transfer.py", "python manage.py tasks"):
        assert not denied(command=command), command
