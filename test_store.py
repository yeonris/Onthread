import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import store
from store import Store, StoreError


@pytest.fixture
def s(tmp_path):
    return Store(tmp_path / "vault")


def make(s):
    idea = s.save("idea", "대화 잊지 않기", "대화를 저장해 이탈을 막는다", "본문", "저장소")
    dec = s.save("decision", "자동 저장", "채팅만 해도 저장", "본문", "저장소", [idea])
    return idea, dec


def test_graph_and_search(s):
    idea, dec = make(s)
    assert (idea, dec) == ("IDEA-001", "DEC-001")
    assert "[[IDEA-001 대화 잊지 않기]]" in next(s.root.rglob("DEC-001*.md")).read_text(encoding="utf-8")
    assert {n[0] for n in s.open(idea)[2]} == {"PRJ-001", "DEC-001"}
    assert s.search("이탈이 생기는 문제")[0][0] == idea          # found with a different particle
    assert s.search('"; drop * (') is not None and s.search("!!") == []
    with pytest.raises(StoreError):
        s.save("decision", "자동 저장", "x", "y", "저장소")


def test_external_edit_delete_and_rebuild(s):
    idea, _ = make(s)
    path = next(s.root.rglob("IDEA-001*.md"))
    path.write_text(path.read_text(encoding="utf-8") + "\n옵시디언에서 추가한 바나나\n", encoding="utf-8")
    assert s.search("바나나")[0][0] == idea
    (s.root / "내메모.md").write_text("일반 메모", encoding="utf-8")
    s.db.close()
    (s.root / ".index.db").unlink()
    again = Store(s.root)
    assert again.search("바나나")[0][0] == idea
    path.unlink()
    assert again.search("바나나") == []


def test_unsafe_titles_stay_inside(s):
    s.save("decision", "../../탈출: a/b", "요약", "본문", "../../밖")
    assert all(p.resolve().is_relative_to(s.root) for p in s.root.rglob("*.md"))
    assert len(list(s.root.rglob("*.md"))) == 2


def test_two_sessions_never_share_an_id(s):
    s.save("project", "앱", "앱", "")
    code = ("import sys; from store import Store; s = Store(sys.argv[1])\n"
            "for i in range(30): s.save('idea', f'{sys.argv[2]} {i}', '요약', '본문', '앱')")
    runs = [subprocess.Popen([sys.executable, "-c", code, s.root, x], cwd=Path(__file__).parent) for x in "abc"]
    assert [r.wait() for r in runs] == [0, 0, 0]
    s.sync()
    assert len({p.name.split()[0] for p in s.root.rglob("IDEA*.md")}) == 90
    assert s.db.execute("select count(*) from notes where type='idea'").fetchone()[0] == 90


def refuse(monkeypatch, where, name, times):
    """Refuse only the first few times, as while another session writes the file."""
    real, left = getattr(where, name), [times]

    def call(path, *a, **k):
        if Path(path).suffix in (".md", ".tmp") and left[0]:
            left[0] -= 1
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(where, name, call)
    return left


@pytest.mark.parametrize("where,name", [(Path, "read_text"), (os, "replace")])
def test_file_busy_for_a_moment_is_tried_again(s, monkeypatch, where, name):
    idea, _ = make(s)
    path = next(s.root.rglob("IDEA-001*.md"))
    path.write_text(path.read_text(encoding="utf-8") + "\n바나나\n", encoding="utf-8")       # force another read
    left = refuse(monkeypatch, where, name, 3)
    assert s.save("decision", "새 결정", "요약", "본문", links=[idea]) == "DEC-002"
    s.update(idea, "고친 요약", "사과")
    assert left == [0] and s.search("사과")[0][0] == idea


def test_note_being_read_elsewhere_can_be_updated(s):
    idea, _ = make(s)
    held = next(s.root.rglob("IDEA-001*.md")).open(encoding="utf-8")       # Windows blocks replacing a file that is being read
    threading.Timer(.3, held.close).start()
    s.update(idea, "고친 요약", "사과")
    assert s.search("사과")[0][0] == idea


def test_file_that_stays_busy_is_reported_and_nothing_changes(s, monkeypatch):
    idea, _ = make(s)
    monkeypatch.setattr(store, "BUSY_WAIT", .1)
    before = {p: p.read_bytes() for p in s.root.rglob("*.md")}
    refuse(monkeypatch, os, "replace", 10 ** 6)
    with pytest.raises(StoreError, match="IDEA-001"):
        s.update(idea, "고친 요약", "사과")
    with pytest.raises(StoreError):
        s.save("decision", "새 결정", "요약", "본문")
    assert {p: p.read_bytes() for p in s.root.rglob("*.md")} == before and not list(s.root.rglob("*.tmp"))
    assert s.search("사과") == [] and "DEC-002" not in [i for i, *_ in s.search("새 결정")]


def test_sessions_can_update_the_same_note_at_once(s):
    make(s)
    code = ("import sys; from store import Store; s = Store(sys.argv[1])\n"
            "for i in range(40): s.update('IDEA-001', f'{sys.argv[2]} {i}', sys.argv[2] * 3000); s.open('IDEA-001')")
    runs = [subprocess.Popen([sys.executable, "-c", code, s.root, x], cwd=Path(__file__).parent) for x in "abc"]
    assert [r.wait() for r in runs] == [0, 0, 0]
    assert s.body("IDEA-001") in [x * 3000 for x in "abc"] and not list(s.root.rglob("*.tmp"))


def test_topics_group_notes_across_projects(s):
    one = s.save("idea", "턴제 전투", "요약", "본문", "앱", topics=["게임"])
    two = s.save("idea", "말하는 상인", "요약", "본문", "다른 앱", links=[one], topics=["LLM", " 게 임 ", "llm"])
    topics = {t: i for i, t in s.db.execute("select id,title from notes where type='topic'")}
    assert set(topics) == {"게임", "LLM"} and s._row(topics["게임"])["project"] == ""
    assert {i for i, k, *_ in s.open(topics["게임"])[2]} == {one, two}
    assert {i for i, k, *_ in s.open(two)[2] if k == "topic"} == set(topics.values())
    assert (s.root / "Topics").is_dir()


def test_everyday_notes_have_their_own_kind(s):
    visit = s.save("record", "병원 다녀옴", "무릎 검사", "본문", topics=["건강"])
    s.save("decision", "저녁 운동", "요약", "본문", links=[visit])
    assert visit == "NOTE-001" and s.topics_of(visit) == ["건강"] and s.search("무릎")[0][0] == visit


def test_topics_can_be_changed_without_losing_other_links(s):
    one = s.save("idea", "가", "요약", "본문")
    two = s.save("idea", "나", "요약", "본문", links=[one], topics=["게임"])
    s.update(two, "요약 2", "본문 2")
    assert s.topics_of(two) == ["게임"]
    s.update(two, "요약 2", "본문 2", topics=["LLM"])
    assert s.topics_of(two) == ["LLM"] and one in {i for i, *_ in s.open(two)[2]}


def test_rejected_note_leaves_no_topic(s):
    s.save("idea", "가", "요약", "본문")
    for bad in (dict(title="가", topics=["새 주제"]), dict(title="나", topics=["a", "b", "c", "d"]),
                dict(title="다", topics=["긴" * 31]), dict(title="라", topics=["새 주제"], links=["IDEA-999"])):
        with pytest.raises(StoreError):
            s.save("idea", bad.pop("title"), "요약", "본문", **bad)
    assert not s.db.execute("select 1 from notes where type='topic'").fetchone()


def test_deleted_topic_number_is_not_given_to_another_topic(s):
    old = s.save("idea", "가", "요약", "본문", topics=["게임"])
    next(s.root.rglob("TOPIC-001*.md")).unlink()
    s.save("idea", "나", "요약", "본문", topics=["요리"])
    assert s.topics_of(old) == []


@pytest.fixture
def merchant(s):
    """A decision and a log hang from the merchant idea, and neither contains the word '상인' (merchant)."""
    idea = s.save("idea", "말하는 상인", "지난 대화를 기억하는 상인", "본문", "앱", topics=["게임"])
    dec = s.save("decision", "작은 모델 사용", "PC에서 바로 돌린다", "본문", "앱", [idea])
    log = s.save("log", "시험해 봄", "답이 2초 걸린다", "본문", "앱", [dec])
    s.save("idea", "전투", "턴제로 싸운다", "본문", "앱", topics=["게임"])
    return idea, dec, log


def near(s, query, project=""):
    return [(i, src) for i, *_, src in s.nearby(s.search(query, project), project)]


def test_search_brings_linked_notes_without_the_words(s, merchant):
    idea, dec, log = merchant
    assert [r[0] for r in s.search("상인")] == [idea]
    assert s.nearby(s.search("상인")) == [(dec, "decision", "작은 모델 사용", "PC에서 바로 돌린다", idea)]
    assert set(near(s, "작은 모델")) == {(idea, dec), (log, dec)}           # both directions
    assert near(s, "없는말") == [] and s.nearby([]) == []


def test_linked_notes_are_few_and_never_repeat_the_results(s, merchant):
    idea, dec, _ = merchant
    more = [s.save("decision", f"상세 {i}", "요약", "본문", "앱", [idea]) for i in range(6)]
    got = near(s, "상인")
    assert len(got) == 3 and got[0][0] == more[-1]                          # no single result takes every place, and recent ones come first
    many = [s.save("idea", f"바나나 {i}", "요약", "본문", "앱") for i in range(5)]
    for i in many:
        for k in range(3):
            s.save("log", f"{i} 기록 {k}", "요약", "본문", "앱", [i])
    found = [r[0] for r in s.search("바나나")]
    got = near(s, "바나나")
    assert len(got) == 5 and {src for _, src in got} <= set(found[:3]) and not {i for i, _ in got} & set(found)
    s.save("decision", "상인과 작은 모델", "요약", "본문", "앱", [dec])
    ids = [i for i, _ in near(s, "상인 작은 모델")]
    assert len(ids) == len(set(ids)) and dec not in ids


def test_hubs_and_other_projects_are_not_brought(s, merchant):
    idea, dec, _ = merchant
    far = s.save("record", "가게 구경", "요약", "본문", "다른 앱", [idea])
    assert {i for i, _ in near(s, "상인")} == {dec, far}
    assert {i for i, _ in near(s, "상인", "앱")} == {dec}
    assert not [i for q in ("상인", "모델", "전투") for i, _ in near(s, q) if i.startswith(("PRJ", "TOPIC"))]
    s.save("project", "바나나", "바나나", "")
    s.save("decision", "딴 일", "요약", "본문", "바나나")
    assert near(s, "바나나") == []                                          # notes of a project are not related notes
    assert {i for i, _ in near(s, "게임")} == {idea, "IDEA-002"}             # finding a topic shows its notes


# ---------- areas of a project ----------
def text(s, nid):
    return (s.root / s._row(nid)["path"]).read_text(encoding="utf-8")


def test_area_belongs_to_one_project(s):
    one = s.save("task", "정류장 표시", "요약", "본문", "버스 게임", area="화면")
    two = s.save("decision", "큰 글씨", "요약", "본문", "버스 게임", area=" 화 면 ")
    three = s.save("task", "로그인", "요약", "본문", "다른 앱", area="화면")
    assert s.area_of(one) == s.area_of(two) == s.area_of(three) == "화면"
    assert s._row(one)["area"] == s._row(two)["area"] == "AREA-001" and s._row(three)["area"] == "AREA-002"
    assert [(t, n) for _, t, n in s.areas("버스 게임")] == [("화면", 2)]
    assert "area: '[[AREA-001 화면]]'" in text(s, one)                       # also linked in the Obsidian graph
    assert {i for i, *_ in s.open("AREA-001")[2]} >= {one, two}
    with pytest.raises(StoreError, match="project"):
        s.save("task", "떠돌이", "요약", "본문", area="화면")
    for kind in ("project", "topic", "area"):
        with pytest.raises(StoreError):
            s.save(kind, "x", "x", "", "" if kind != "area" else "버스 게임", area="화면")


def test_area_can_be_changed_or_removed(s):
    nid = s.save("task", "정류장", "요약", "본문", "버스 게임", area="화면")
    s.update(nid, "요약 2", "본문 2")
    assert s.area_of(nid) == "화면"
    s.update(nid, "요약 2", "본문 2", area="서버")
    assert s.area_of(nid) == "서버" and [(t, n) for _, t, n in s.areas("버스 게임")] == [("화면", 0), ("서버", 1)]
    s.update(nid, "요약 2", "본문 2", area="")
    assert s.area_of(nid) == ""


def test_rejected_note_leaves_no_area(s):
    s.save("task", "정류장", "요약", "본문", "버스 게임")
    for bad in (dict(title="정류장"), dict(title="나", links=["DEC-099"]), dict(title="다", links=["TASK-001"], rels={"TASK-001": "몰라"})):
        with pytest.raises(StoreError):
            s.save("task", bad.pop("title"), "요약", "본문", "버스 게임", area="화면", **bad)
    assert s.areas("버스 게임") == []


def test_search_can_be_narrowed_to_an_area(s):
    one = s.save("task", "느린 지도", "요약", "본문", "버스 게임", area="화면")
    two = s.save("task", "느린 저장", "요약", "본문", "버스 게임", area="서버")
    assert {r[0] for r in s.search("느린", "버스 게임")} == {one, two}
    assert [r[0] for r in s.search("느린", "버스 게임", area="서버")] == [two]
    with pytest.raises(StoreError, match="화면.*서버"):                      # an unknown area lists the existing ones
        s.search("느린", "버스 게임", area="기획")
    with pytest.raises(StoreError, match="project"):
        s.search("느린", area="서버")


# ---------- relations ----------
@pytest.fixture
def story(s):
    """Earlier decision → new decision, issue → task that solved it → next task."""
    old = s.save("decision", "지도는 직접 그린다", "요약", "본문", "버스 게임")
    new = s.save("decision", "공공데이터 사용", "요약", "본문", "버스 게임", rels={old: "replaces"})
    bug = s.save("issue", "정류장 저장이 느림", "요약", "본문", "버스 게임")
    fix = s.save("task", "묶어서 저장", "요약", "본문", "버스 게임", [new], rels={bug: "solves", new: "reason"})
    nxt = s.save("task", "노선 그리기", "요약", "본문", "버스 게임", rels={fix: "follows"})
    return old, new, bug, fix, nxt


def test_relations_are_written_and_read_both_ways(s, story):
    old, new, bug, fix, nxt = story
    assert f"solves:\n- '[[{bug} 정류장 저장이 느림]]'" in text(s, fix) and "related" not in text(s, fix)
    seen = lambda i: {n: how for n, _, _, how in s.open(i)[2] if not n.startswith("PRJ")}
    assert seen(fix) == {bug: "issue solved", new: "reason", nxt: "later work"}
    assert seen(new) == {old: "earlier version", fix: "result"} and seen(bug) == {fix: "solved by"} and seen(old) == {new: "newer version"}


def test_relation_can_be_added_later(s, story):
    old, new, bug, *_ = story
    idea = s.save("idea", "가", "요약", "본문", links=[old, bug])
    s.update(idea, "요약", "본문", links=[old], rels={old: "reason"})
    assert dict((n, how) for n, _, _, how in s.open(idea)[2]) == {old: "reason", bug: ""}
    for bad in ({old: "비슷함"}, {idea: "reason"}, {"DEC-099": "reason"}, {"PRJ-001": "reason"}):
        with pytest.raises(StoreError):
            s.update(idea, "요약", "본문", rels=bad)


def test_replaced_note_points_to_the_one_in_force(s, story):
    old, new, *_ = story
    assert s.newest(old) == new and s.newest(new) == ""
    last = s.save("decision", "유료 지도 사용", "요약", "본문", "버스 게임", rels={new: "replaces"})
    assert s.newest(old) == s.newest(new) == last
    s.update(last, "요약", "본문", rels={old: "follows"})
    s.update(old, "요약", "본문", rels={last: "replaces"})                       # two notes wrongly replacing each other do not cause a hang
    assert s.newest(new) in (old, last)


def test_replacement_comes_first_among_linked_notes(s, story):
    old, new, *_ = story
    for i in range(4):
        s.save("log", f"딸린 것 {i}", "요약", "본문", "버스 게임", [old])
    assert s.nearby(s.search("직접 그린다"))[0][0] == new


def test_relations_written_by_hand_are_read(s, story):
    old, new, bug, fix, _ = story
    path = s.root / s._row(old)["path"]
    path.write_text(path.read_text(encoding="utf-8").replace("title:", f"solves: '[[{bug}]]'\ntitle:", 1), encoding="utf-8")
    assert (bug, "issue solved") in {(n, how) for n, _, _, how in s.open(old)[2]}


def test_my_words_are_kept_and_found(s):
    nid = s.save("decision", "지도", "요약", "본문", quote="그냥 공공데이타 쓰자")
    assert s.meta(nid)["quote"] == "그냥 공공데이타 쓰자" and s.search("공공데이타")[0][0] == nid
    s.update(nid, "요약 2", "본문 2")
    assert s.meta(nid)["quote"] == "그냥 공공데이타 쓰자"


def test_only_memory_kinds_remain(s):
    assert set(store.PREFIX) == {"project", "area", "topic", "request", "record", "idea", "mechanism", "decision", "issue", "task", "log"}
    for kind in ("목표", "요구사항", "변경제안"):
        with pytest.raises(StoreError):
            s.save(kind, "x", "x", "x", "앱")


def test_request_needs_my_words(tmp_path):
    s = Store(tmp_path)
    for quote in ("", "  "):
        with pytest.raises(StoreError, match="quote"):
            s.save("request", "크게", "크게 한다", "", "앱", quote=quote)
    assert s.save("request", "크게", "크게 한다", "", "앱", quote="좀 크게해줘") == "ASK-001"
    assert s.search("크게해줘")[0][0] == "ASK-001"


# ---------- notes stored with Korean names ----------
def test_notes_with_korean_names_are_read_and_rewritten_only_when_changed(s, story):
    old, new, bug, fix, nxt = story
    s.save("record", "산책", "요약", "본문", "Unsorted", topics=["건강"])
    names = {"decision": "결정", "issue": "문제", "task": "작업", "project": "프로젝트", "record": "기록", "topic": "주제"}
    for path in s.root.rglob("*.md"):
        lines = path.read_text(encoding="utf-8").replace("title: Unsorted", "title: 미분류").splitlines()
        lines = [f"type: {names[l[6:]]}" if l.startswith("type: ") else l for l in lines]
        for en, ko in (("reason", "이유"), ("solves", "해결"), ("replaces", "대체"), ("follows", "이어짐")):
            lines = [f"{ko}:" if l == f"{en}:" else l for l in lines]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    again = Store(s.root)
    assert again._row(fix)["type"] == "task" and again.newest(old) == new
    assert {n: how for n, _, _, how in again.open(fix)[2] if how} == {bug: "issue solved", new: "reason", nxt: "later work"}
    assert again.project_id("미분류") == again.project_id("Unsorted") == "PRJ-002" and again.topics_of("NOTE-001") == ["건강"]
    before = {p: p.read_bytes() for p in s.root.rglob("*.md")}
    again.update(fix, "고친 요약", "본문", links=[old])
    changed = [p for p in before if p.read_bytes() != before[p]]
    assert [p.name.split()[0] for p in changed] == [fix]                    # only the edited note is rewritten in English
    meta = again.meta(fix)
    assert "type: task" in text(again, fix) and "solves:" in text(again, fix) and "해결:" not in text(again, fix) and meta["related"]


def test_korean_names_are_accepted_when_saving(s):
    old = s.save("결정", "가", "요약", "본문", "앱")
    new = s.save("decision", "나", "요약", "본문", "앱", rels={old: "대체"})
    assert s._row(old)["type"] == "decision" and s.newest(old) == new and "replaces:" in text(s, new)
    with pytest.raises(StoreError):
        s.save("decision", "가", "요약", "본문", "앱")
    assert s.save("프로젝트", "미분류", "요약", "") == s.project_id("Unsorted")
