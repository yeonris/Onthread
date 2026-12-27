"""아티팩트 화면을 가짜 저장소로 돌려 보는 테스트. playwright와 크롬이 없으면 건너뛴다.
실행: python -m pytest -q artifact   (CHROME=/크롬/경로 로 브라우저 지정 가능)"""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import transfer  # noqa: E402
from store import Store  # noqa: E402
OLD = json.loads((HERE.parent / "docs/data/notes.json").read_text(encoding="utf-8"))       # 개발 추적이 있던 때의 형식
NOTES = list(transfer.check(OLD)[0].values())
MOCK = """(()=>{const S=%s,cbs=[];window.S=S;const snap=()=>({metadata:{fromCache:false},docs:Object.entries(S).map(([id,d])=>({id,data:()=>Object.freeze({...d})}))}),fire=()=>cbs.forEach(f=>setTimeout(()=>f(snap()),0));
const db={collection:()=>({get:async()=>snap(),onSnapshot:f=>{cbs.push(f);fire()}}),doc:p=>{const i=p.split('/')[1];return{set:async d=>{S[i]=d;fire()},update:async d=>{if(!S[i])throw{code:'x'};S[i]={...S[i],...d};fire()},delete:async()=>{delete S[i];fire()}}}};
const sample=async()=>({});sample.json=async p=>{if(!window.R)throw{code:'not_granted'};return window.R};window.claude={use:async n=>n==='db'?db:n==='sample'?sample:null}})()"""
QUOTE = "매일 아침 요약을 보내줘야 해"


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
        try:
            b = p.chromium.launch(executable_path=chrome)
        except sync_api.Error as e:
            pytest.skip(f"브라우저를 열 수 없음: {e}")
        yield b
        b.close()


@pytest.fixture(params=[(390, 760), (1100, 720)], ids=["phone", "desktop"])
def page(browser, request):
    pg, errors = browser.new_page(viewport=dict(width=request.param[0], height=request.param[1])), []
    pg.set_default_timeout(8000)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.add_init_script(MOCK % json.dumps({n["id"]: {k: v for k, v in n.items() if k != "id"} for n in NOTES}))
    pg.goto((HERE / "index.html").as_uri(), wait_until="domcontentloaded")
    pg.wait_for_function("document.getElementById('empty').hidden")
    yield pg
    assert errors == []
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    pg.close()


def send(pg, text, reply):
    pg.evaluate("r => { window.R = r }", reply)
    pg.fill("#text", text)
    pg.click("#send")
    pg.wait_for_function("document.getElementById('text').value === ''")


def test_sorts_with_areas_relations_and_undo(page):
    send(page, QUOTE + ". 저장이 느려서 묶었다", {"notes": [
        {"key": "f", "type": "작업", "title": "묶어서 저장", "area": "서 버", "links": ["해결:p", "이유: d", "비슷함:DEC-001", "이어짐:없음"]},
        {"key": "p", "type": "문제", "title": "저장이 느림", "area": "서버"},
        {"key": "d", "type": "결정", "title": "아침 요약", "summary": "<img src=x>", "quote": QUOTE, "links": ["대체:DEC-001"], "topics": ["알림"]},
        {"key": "x", "type": "결정", "title": "지어냄", "quote": "결제 기능도 넣어 줘"},
        {"key": "g", "type": "목표", "title": "없어진 종류"}, {"key": "a", "type": "담당", "title": "몰래 만든 담당"}]})
    s = page.evaluate("S")
    assert s["TASK-010"]["rels"] == {"ISSUE-001": "해결", "DEC-002": "이유"} and "DEC-001" in s["TASK-010"]["links"]
    assert s["DEC-002"]["rels"] == {"DEC-001": "대체"} and s["DEC-002"]["quote"] == QUOTE and s["DEC-003"]["quote"] == ""
    assert s["TASK-010"]["area"] == s["ISSUE-001"]["area"] == "AREA-001" and s["AREA-001"]["project"] == s["TASK-010"]["project"]
    assert [n["title"] for n in s.values() if n["type"] == "담당"] == ["서버"] and page.locator("img").count() == 0
    assert set(s["TASK-010"]) == transfer.FIELDS - {"id"}
    page.click("#undo")
    page.wait_for_function("Object.keys(S).length === 21")


def test_saves_as_note_without_claude(page):
    send(page, "그냥 떠오른 생각", None)
    assert page.evaluate("S['NOTE-001'].body") == "그냥 떠오른 생각"


def test_search(page):
    page.fill("#q", "이탈이")
    assert page.locator("#list span").first.inner_text() == "개발 목표 이탈 방지"


def export(pg):
    pg.click("#v-list")
    pg.click('[data-move="내보내기"]')
    data = json.loads(pg.input_value("#ex"))
    pg.click('[data-a="닫기"]')
    return data


def preview(pg, data):
    if pg.locator('#note [data-a="닫기"]').is_visible():
        pg.click('#note [data-a="닫기"]')
    pg.click("#v-list")
    pg.click('[data-move="가져오기"]')
    pg.fill("#im", data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
    pg.click('[data-a="미리 보기"]')


def bring(pg, data, button="다른 노트는 두고 가져오기"):
    preview(pg, data)
    pg.click(f'[data-a="{button}"]')
    pg.wait_for_function("document.getElementById('note').hidden && !document.getElementById('send').disabled")
    return pg.inner_text("#msg")


def shown(data):
    return {n["id"]: n for n in data["notes"]}


def test_export_has_the_agreed_format(page):
    data = export(page)
    assert data["format"] == 2 and shown(data) == {n["id"]: n for n in NOTES}


def test_notes_saved_by_the_old_page_are_read_in_the_new_shape(page):
    """지금 쓰는 아티팩트에는 예전 모양의 노트가 있다. 고칠 때 그 노트만 새 모양으로 저장된다."""
    page.evaluate("l => claude.use('db').then(async db => { for (const { id, ...d } of l) await db.doc('notes/' + id).set(d) })", OLD["notes"])
    assert shown(export(page)) == {n["id"]: n for n in NOTES}
    page.locator('#list [data-id="REQ-002"]').click()
    page.click('[data-a="고치기"]')
    page.fill("#f-summary", "새 요약")
    page.click("#ef .main")
    page.wait_for_function("document.getElementById('msg').textContent === '저장했습니다'")
    s = page.evaluate("S")
    assert set(s["REQ-002"]) == transfer.FIELDS - {"id"} and s["REQ-002"]["type"] == "결정" and "완료 기준: " in s["REQ-002"]["body"]
    assert s["REQ-003"]["type"] == "요구사항"                                # 손대지 않은 노트는 그대로 둔다
    page.click('#note [data-a="닫기"]')
    preview(page, OLD)
    page.wait_for_selector('[data-a="다른 노트는 두고 가져오기"]')
    assert "같음 20" in page.inner_text("#note")


def test_old_file_is_read(page):
    preview(page, OLD)
    page.wait_for_selector('[data-a="다른 노트는 두고 가져오기"]')
    assert "새로 0, 바뀜 0, 같음 21" in page.inner_text("#note")


def test_phone_and_pc_exchange_notes(page, tmp_path):
    """폰에서 적은 노트가 PC에, PC에서 고친 것이 폰에 나타나고 어느 쪽도 사라지지 않는다."""
    pc = Store(tmp_path / "vault")
    pc.save("아이디어", "PC에서 먼저 적은 것", "PC 요약", "PC 본문")
    r = transfer.load(pc, export(page))
    assert r.renumbered == {"IDEA-001": "IDEA-002"} and len(r.new) == 21
    pc.update("IDEA-002", "PC에서 고침", "PC에서 고친 본문")
    assert "새로 1, 바뀜 1, 같음 20" in bring(page, transfer.dump(pc))
    assert page.evaluate("S['IDEA-001'].summary") == "PC에서 고침"
    assert page.evaluate("Object.values(S).filter(n => n.title === 'PC에서 먼저 적은 것').length") == 1
    page.evaluate("S['IDEA-001'] = {...S['IDEA-001'], summary: '폰에서 다시 고침', updatedAt: new Date(Date.now() + 5000).toISOString()}")
    r = transfer.load(pc, export(page))
    assert r.updated == ["IDEA-002"] and not r.conflicts and not r.new
    assert "새로 0, 바뀜 0, 같음 22" in bring(page, transfer.dump(pc))
    assert len(transfer.dump(pc)["notes"]) == page.evaluate("Object.keys(S).length") == 22


def test_import_can_be_undone_at_once(page):
    before = page.evaluate("JSON.stringify(S)")
    data = export(page)
    data["notes"][1].update(summary="바뀐 요약", rels={data["notes"][1]["links"][0]: "이유"} if data["notes"][1]["links"] else {}, updatedAt="2027-01-01T00:00:00.000Z")
    data["notes"].append({**data["notes"][1], "id": "IDEA-009", "title": "새 노트", "createdAt": "2027-01-01T00:00:00.000Z"})
    data["synced"] = {}
    bring(page, data, "파일 쪽으로")
    assert page.evaluate("S['IDEA-001'].summary") == "바뀐 요약" and page.evaluate("Object.keys(S).length") == 22
    page.click("#undo")
    page.wait_for_function("document.getElementById('msg').textContent === '되돌렸습니다'")
    assert json.loads(page.evaluate("JSON.stringify(S)")) == json.loads(before)


def test_changes_on_both_sides_are_shown_not_overwritten(page):
    data = export(page)
    data["notes"][1].update(summary="<img src=x>", updatedAt="2027-01-01T00:00:00.000Z")
    old = page.evaluate("S['IDEA-001'].summary")
    preview(page, data)
    page.wait_for_selector('[data-a="여기 쪽으로"]')
    assert "IDEA-001" in page.inner_text("#note") and "<img src=x>" in page.inner_text("#note")
    assert page.locator("img").count() == 0
    page.click('[data-a="다른 노트는 두고 가져오기"]')
    page.wait_for_function("document.getElementById('note').hidden")
    assert page.evaluate("S['IDEA-001'].summary") == old


@pytest.mark.parametrize("change", [{"type": "없음"}, {"type": "목표"}, {"id": "REQ-001"}, {"status": "완료"}, {"createdAt": "어제"},
                                    {"body": None}, {"rels": {"IDEA-001": "몰라"}}, {"rels": {"IDEA-099": "이유"}}, {"rels": []}, {"area": "REQ-001"}])
def test_bad_import_changes_nothing(page, change):
    data, before = export(page), page.evaluate("JSON.stringify(S)")
    data["notes"][-1].update(change)
    for text in (data, "{", {"format": 2}, {"format": 3, "notes": []}):
        preview(page, text)
        page.wait_for_function("document.getElementById('im-say').textContent")
    assert page.evaluate("JSON.stringify(S)") == before


def test_same_rules_as_the_pc(page, tmp_path):
    """같은 두 묶음을 화면과 PC에서 각각 합치면 판정이 같다."""
    here = export(page)
    data = json.loads(json.dumps(here))
    n = shown(data)
    n["IDEA-001"].update(createdAt="2026-12-25T00:00:00.000Z", title="다른 노트")
    n["HOW-001"].update(links=["IDEA-001", "IDEA-077"], rels={"IDEA-001": "이유"}, area="AREA-001")
    n["PRJ-001"].update(createdAt="2026-12-25T00:00:00.000Z")
    n["HOW-002"].update(links=[*reversed(n["HOW-002"]["links"])])
    data["notes"].append({**n["DEC-001"], "id": "AREA-001", "type": "담당", "title": "화면", "body": "", "links": [], "rels": {}})
    n["DEC-001"].update(body="양쪽이 다름")
    pc = Store(tmp_path / "vault")
    transfer.load(pc, here)
    for p in pc.root.rglob("*.md"):         # 화면처럼 맞춘 기록이 없는 상태로 만든다
        p.write_text("".join(l for l in p.read_text(encoding="utf-8").splitlines(True) if not l.startswith("synced:")), encoding="utf-8")
    r = transfer.load(pc, data)
    preview(page, data)
    page.wait_for_selector("#note h3")
    text = page.inner_text("#note")
    assert f"새로 {len(r.new)}, 바뀜 {len(r.updated)}, 같음 {len(r.same)}, 여기 것 유지 {len(r.kept)}, 고를 것 {len(r.conflicts)}" in text
    assert len(r.new) == 2 and len(r.conflicts) >= 2 and "PRJ-001" in r.same and "HOW-002" in r.same
    for old, new in r.renumbered.items():
        assert f"{old} → {new}" in text
    assert "HOW-001 → IDEA-077" in text and all(c.id in text for c in r.conflicts)


def put(pg, nid, **fields):
    """다른 기기에서 저장한 것처럼 노트를 넣는다."""
    pg.evaluate("([i, d]) => claude.use('db').then(db => db.doc('notes/' + i).set({...S[i], ...d}))", [nid, fields])


def blank(**fields):
    return {**{k: "" for k in NOTES[0]}, "links": [], "rels": {}, "createdAt": "2026-12-26T09:00:00.000Z", "updatedAt": "2026-12-26T09:00:00.000Z", **fields}


def pane(pg, name):
    pg.click("#p-talk" if name == "대화" else "#p-work")


def flow(pg):
    return pg.evaluate("[...document.querySelectorAll('#flow [data-id]')].map(b => b.dataset.id)")


def topic(pg, nid, title):
    put(pg, nid, **blank(type="주제", title=title, summary=title, createdAt="2026-12-20T00:00:00.000Z"))


def idea(pg, nid, title, *links, kind="아이디어", at="01", project=""):
    put(pg, nid, **blank(type=kind, title=title, summary="요약", links=list(links), project=project, createdAt=f"2026-12-27T{at}:00:00.000Z"))


@pytest.fixture
def topics(page):
    """대화 칸. 게임: 상인(결정, 진행), 전투. LLM: 상인. 나머지 21개는 프로젝트도 주제도 없다."""
    page.evaluate("l => claude.use('db').then(async db => { for (const i of l) await db.doc('notes/' + i).update({project: ''}) })", [n["id"] for n in NOTES])
    pane(page, "대화")
    topic(page, "TOPIC-001", "게임")
    topic(page, "TOPIC-002", "LLM")
    idea(page, "IDEA-011", "전투", "TOPIC-001", at="01")
    idea(page, "IDEA-012", "말하는 상인", "TOPIC-001", "TOPIC-002", at="02")
    idea(page, "LOG-011", "시험해 봄", "IDEA-012", kind="진행", at="05")
    idea(page, "DEC-011", "작은 모델 사용", "IDEA-012", kind="결정", at="03")
    page.wait_for_selector('#flow [data-id="DEC-011"]')
    return page


def edges(pg):
    return {tuple(e) for e in pg.evaluate("[...document.querySelectorAll('#flow path[data-t]')].map(p => [p.dataset.f, p.dataset.t])")}


def wide(pg):
    return pg.viewport_size["width"] >= 700


def test_lines_are_real_links_not_a_fixed_order(topics):
    idea(topics, "LOG-012", "모델 바꿔 봄", "DEC-011", kind="진행", at="06")
    topics.wait_for_selector('#flow [data-id="LOG-012"]')
    e = edges(topics)
    assert {("TOPIC-001", "IDEA-012"), ("TOPIC-001", "IDEA-011"), ("IDEA-012", "DEC-011"), ("IDEA-012", "LOG-011"), ("DEC-011", "LOG-012")} <= e
    assert ("DEC-011", "LOG-011") not in e                                   # 시간이 이어질 뿐 연결은 아니다
    assert {("none", "IDEA-001"), ("none", "DEC-001"), ("IDEA-001", "GOAL-001"), ("REQ-003", "HOW-001")} <= e
    assert "주제 없음" in topics.inner_text("#flow")


def test_idea_in_two_topics(topics):
    ids = flow(topics)
    if wide(topics):
        assert len(ids) == len(set(ids)) and {("TOPIC-001", "IDEA-012"), ("TOPIC-002", "IDEA-012")} <= edges(topics)
    else:
        assert ids.count("IDEA-012") == 2 and ids.count("DEC-011") == 1
        assert ids.index("TOPIC-002") < len(ids) - 1 - ids[::-1].index("IDEA-012")


def test_everyday_talk_is_kept_as_notes(topics, tmp_path):
    topics.evaluate("claude.use('sample').then(s => { const j = s.json; s.json = p => { window.ASKED = p; return j(p) } })")
    send(topics, "무릎이 아파서 병원에 다녀왔고 저녁마다 걷기로 했다", {"notes": [
        {"key": "a", "type": "기록", "title": "병원 다녀옴", "summary": "무릎 검사", "topics": ["건강"]},
        {"key": "b", "type": "결정", "title": "저녁마다 걷기", "links": ["a"]}]})
    assert {("TOPIC-003", "NOTE-001"), ("NOTE-001", "DEC-012")} <= edges(topics)
    asked = topics.evaluate("window.ASKED")
    assert "기록은" in asked and "해결" in asked and "요구사항" not in asked
    pc = Store(tmp_path / "vault")
    transfer.load(pc, export(topics))
    assert pc.topics_of("NOTE-001") == ["건강"]


def test_linked_note_is_not_lost_from_its_own_topic(topics):
    topic(topics, "TOPIC-003", "건강")
    idea(topics, "NOTE-001", "오래 앉아 허리가 아픔", "IDEA-011", "TOPIC-003", kind="기록", at="07")
    topics.wait_for_selector('#flow [data-id="NOTE-001"]')
    assert ("IDEA-011", "NOTE-001") in edges(topics)
    assert any(f == "TOPIC-003" and t.endswith("NOTE-001") for f, t in edges(topics))
    assert "1개" in topics.inner_text('#flow [data-id="TOPIC-003"]')


def test_every_note_is_drawn(topics):
    assert set(flow(topics)) == set(topics.evaluate("Object.entries(S).filter(([, n]) => n.type !== '프로젝트').map(([i]) => i)"))


@pytest.fixture
def story(topics):
    """예전 결정을 새 결정이 대신하고, 작업이 문제를 해결했다."""
    put(topics, "AREA-001", **blank(type="담당", title="서버", summary="서버", project="PRJ-001"))
    put(topics, "ISSUE-001", **blank(type="문제", title="저장이 <b>느림</b>", project="PRJ-001", area="AREA-001"))
    put(topics, "DEC-012", **blank(type="결정", title="큰 모델 사용", project="PRJ-001", area="AREA-001", links=["DEC-011"], rels={"DEC-011": "대체"}))
    put(topics, "TASK-011", **blank(type="작업", title="묶어서 저장", project="PRJ-001", area="AREA-001", links=["ISSUE-001", "DEC-012"],
                                    rels={"ISSUE-001": "해결", "DEC-012": "이유"}))
    pane(topics, "프로젝트")
    topics.wait_for_selector('#flow [data-id="TASK-011"]')
    return topics


def test_note_shows_relations_and_what_is_in_force(story):
    story.locator('#flow [data-id="TASK-011"]').first.click()
    near = lambda: story.evaluate("[...document.querySelectorAll('#note .near')].map(b => [b.firstChild.textContent, b.lastChild.textContent])")
    assert near() == [["이유", "큰 모델 사용"], ["해결한 문제", "저장이 <b>느림</b>"]]
    assert "서버" in story.inner_text("#note dl")
    story.click('#note .near[data-id="DEC-012"]')
    assert ["예전 내용", "작은 모델 사용"] in near() and ["결과", "묶어서 저장"] in near() and story.locator("#note .now").count() == 0
    story.click('#note .near[data-id="DEC-011"]')
    assert "지금은 큰 모델 사용" in story.inner_text("#note .now")
    story.click("#note .now button")
    assert story.inner_text("#note h2") == "큰 모델 사용"
    story.click('#note dl [data-id="AREA-001"]')
    assert {x[1] for x in near()} == {"저장이 <b>느림</b>", "큰 모델 사용", "묶어서 저장"}
    story.click("#v-list")
    assert "바뀜" not in story.inner_text('#list [data-id="DEC-012"]')
    pane(story, "대화")
    assert "바뀜" in story.inner_text('#list [data-id="DEC-011"]')


def words(pg):
    return pg.evaluate("[...document.querySelectorAll('#flow svg text')].map(t => t.textContent)")


def block(pg, key):
    return pg.inner_text(f'#flow [data-key="{key}"]')


def test_project_branches_into_areas_and_work(story):
    e = edges(story)
    assert {("PRJ-001", "AREA-001"), ("AREA-001", "ISSUE-001"), ("AREA-001", "DEC-012"), ("ISSUE-001", "TASK-011")} <= e
    assert ("AREA-001", "TASK-011") not in e and ("none", "TASK-011") not in e
    assert "3개" in block(story, "AREA-001") and flow(story)[0] == "PRJ-001" and len(flow(story)) == 5
    if wide(story):
        assert ("DEC-012", "TASK-011") in e and words(story).count("해결") == 1 and "이유" in words(story)
    else:
        assert "해결" in block(story, "TASK-011")
    assert "대체: 작은 모델 사용" in block(story, "DEC-012")                    # 선을 그을 수 없는 자리의 관계는 글로 적는다
    assert "바뀜" not in block(story, "DEC-012")
    pane(story, "대화")
    assert "바뀜" in block(story, "DEC-011") and "프로젝트로 이어짐: 큰 모델 사용" in block(story, "DEC-011")


def test_project_and_talk_are_apart(story):
    put(story, "ISSUE-001", links=["TOPIC-002"])
    put(story, "PRJ-002", **blank(type="프로젝트", title="미분류"))
    idea(story, "IDEA-013", "정해지지 않은 생각", project="PRJ-002")
    idea(story, "DEC-013", "상인 말투", "IDEA-012", kind="결정", project="PRJ-001", at="08")
    story.wait_for_selector('#flow [data-id="DEC-013"]')
    assert set(flow(story)) == {"PRJ-001", "AREA-001", "ISSUE-001", "DEC-012", "TASK-011", "DEC-013"}
    assert ("common/PRJ-001", "DEC-013") in edges(story) and "대화에서 나옴: 말하는 상인" in block(story, "DEC-013")
    assert story.locator("#proj").is_visible() and "미분류" not in story.inner_text("#proj")
    story.click("#v-list")
    assert "상인 말투" in story.inner_text("#list") and "정해지지 않은" not in story.inner_text("#list")
    pane(story, "대화")
    assert "정해지지 않은" in story.inner_text("#list") and "상인 말투" not in story.inner_text("#list")
    story.click("#v-flow")
    assert not {"PRJ-001", "PRJ-002", "AREA-001", "ISSUE-001", "DEC-013"} & set(flow(story)) and ("none", "IDEA-013") in edges(story)
    assert "프로젝트에 1개" in block(story, "TOPIC-002") and not story.locator("#proj").is_visible()
    story.fill("#q", "말투")                                                 # 찾기는 두 칸을 모두 찾는다
    story.click('#list [data-id="DEC-013"]')
    assert story.locator("#p-work").get_attribute("aria-pressed") == "true"
    story.reload(wait_until="domcontentloaded")
    story.wait_for_function("document.getElementById('empty').hidden")
    assert story.locator("#p-work").get_attribute("aria-pressed") == "true"   # 보던 칸을 기억한다


def test_my_words_lead_to_decisions_and_work(story):
    ask = dict(type="요청", project="PRJ-001", summary="뜻")
    put(story, "ASK-001", **blank(**ask, title="지도 크게", quote="지도좀 <b>크게</b>해줘", createdAt="2026-12-27T08:00:00.000Z"))
    put(story, "DEC-013", **blank(type="결정", title="지도 두 배", project="PRJ-001", links=["ASK-001"], rels={"ASK-001": "이유"}))
    put(story, "TASK-012", **blank(type="작업", title="지도 키움", project="PRJ-001", links=["DEC-013"], rels={"DEC-013": "이유"}))
    put(story, "ASK-002", **blank(**ask, title="소리", quote="소리도 넣자"))
    put(story, "ASK-003", **blank(**ask, title="느려", quote="왜이렇게 느려", area="AREA-001"))
    put(story, "ASK-004", **blank(**ask, title="전부 한국어로", quote="한국어로"))
    put(story, "ISSUE-001", links=["ASK-004"], rels={"ASK-004": "이유"})
    story.wait_for_function("document.querySelector('#flow [data-key=\"ISSUE-001\"]')?.innerText.includes('전부 한국어로')")
    e = edges(story)
    assert {("PRJ-001", "common/PRJ-001"), ("common/PRJ-001", "ASK-001"), ("ASK-001", "DEC-013"), ("DEC-013", "TASK-012"), ("AREA-001", "ASK-003")} <= e
    keys = [r[4] for r in sorted(rects(story), key=lambda r: r[1])]
    assert keys.index("common/PRJ-001") < keys.index("AREA-001")
    assert "지도좀 <b>크게</b>해줘" in block(story, "ASK-001") and "없음" not in block(story, "ASK-001")
    assert "아직 이어진 일 없음" in block(story, "ASK-002") and "아직 이어진 일 없음" in block(story, "ASK-003")
    assert "이어진 일 1개" in block(story, "ASK-004")                           # 다른 담당으로 이어졌다
    if wide(story):
        assert "요청" in story.inner_text("#key")
    story.click('#flow [data-id="ASK-001"]')
    assert "내가 한 말" in story.inner_text("#note") and "지도좀 <b>크게</b>해줘" in story.inner_text("#note pre")
    story.click("#v-list")
    assert story.locator("#list h3").first.inner_text() == "요청"


def test_my_words_come_before_where_they_came_from(story):
    put(story, "ASK-001", **blank(type="요청", title="지도 크게", quote="지도좀 크게해줘", project="PRJ-001", links=["IDEA-012"]))
    story.wait_for_selector('#flow [data-id="ASK-001"]')
    text = block(story, "ASK-001")
    assert text.index("지도좀 크게해줘") < text.index("대화에서 나옴")


def test_menu_leaves_room_for_the_map(story):
    if not wide(story):
        assert story.locator("nav").bounding_box()["height"] <= 116
        for i in ("#p-work", "#p-talk", "#v-flow", "#v-graph", "#v-list"):
            box = story.locator(i).bounding_box()
            assert box["width"] >= 44 and box["height"] >= 38, i


def test_what_i_send_from_talk_stays_in_talk(topics):
    """AI가 프로젝트 이름과 담당을 적어도 따르지 않는다."""
    topics.evaluate("claude.use('sample').then(s => { const j = s.json; s.json = p => { window.ASKED = p; return j(p) } })")
    assert "대화" in topics.get_attribute("#text", "placeholder")
    send(topics, "저장이 느려서 답답했다", {"project": "통합 기록 저장소", "notes": [
        {"key": "a", "type": "기록", "title": "답답한 날", "area": "서버", "links": ["DEC-001"]},
        {"key": "b", "type": "요청", "title": "빠르게", "quote": "저장이 느려서 답답했다"}]})
    s = topics.evaluate("S")
    assert s["NOTE-001"]["project"] == s["NOTE-002"]["project"] == "PRJ-002" and s["PRJ-002"]["title"] == "미분류"
    assert s["NOTE-001"]["area"] == "" and s["NOTE-001"]["links"] == ["DEC-001"] and not [i for i in s if i.startswith(("AREA", "ASK"))]
    assert topics.locator("#p-talk").get_attribute("aria-pressed") == "true" and "NOTE-001" in flow(topics)
    assert "프로젝트 중에" not in topics.evaluate("window.ASKED") and "대화" in topics.inner_text("#msg")


def test_chosen_project_wins_and_only_all_is_guessed(topics):
    pane(topics, "프로젝트")
    assert "AI가" in topics.get_attribute("#text", "placeholder")
    send(topics, "산책했다", {"notes": [{"key": "a", "type": "기록", "title": "산책"}]})
    assert topics.locator("#p-talk").get_attribute("aria-pressed") == "true"                # 어느 프로젝트의 일도 아니면 대화 칸을 보인다
    pane(topics, "프로젝트")
    topics.select_option("#proj", "PRJ-001")
    assert "통합 기록 저장소" in topics.get_attribute("#text", "placeholder")
    send(topics, "지도를 키웠다", {"project": "다른 앱", "notes": [{"key": "a", "type": "작업", "title": "지도 키움"}]})
    assert topics.evaluate("Object.values(S).find(n => n.title === '지도 키움').project") == "PRJ-001"


def test_requests_are_kept_only_with_real_words(topics):
    pane(topics, "프로젝트")
    topics.evaluate("claude.use('sample').then(s => { const j = s.json; s.json = p => { window.ASKED = p; return j(p) } })")
    send(topics, "지도좀 크게해줘. 그리고 소리도", {"project": "통합 기록 저장소", "notes": [
        {"key": "a", "type": "요청", "title": "지도 크게", "summary": "지도를 키운다", "quote": "지도좀 크게해줘"},
        {"key": "b", "type": "요청", "title": "소리", "quote": "소리를 꼭 넣어 주세요"},
        {"key": "c", "type": "결정", "title": "두 배로", "links": ["이유:a"]}]})
    s = topics.evaluate("S")
    assert s["ASK-001"]["quote"] == "지도좀 크게해줘" and "ASK-002" not in s and s["NOTE-001"]["title"] == "소리"
    assert s["DEC-012"]["rels"] == {"ASK-001": "이유"} and "요청은" in topics.evaluate("window.ASKED")
    assert topics.locator("#p-work").get_attribute("aria-pressed") == "true" and "ASK-001" in flow(topics)      # 들어간 칸을 보인다
    assert "통합 기록 저장소" in topics.inner_text("#msg")
    topics.click("#undo")
    topics.wait_for_function("!S['ASK-001']")


def test_empty_project_is_still_shown(topics):
    pane(topics, "프로젝트")
    assert flow(topics) == ["PRJ-001"] and "아직 없음" in block(topics, "PRJ-001")


def test_long_area_is_folded_and_latest_work_comes_first(story):
    for i in range(20, 30):
        put(story, f"TASK-0{i}", **blank(type="작업", title=f"일 {i}", project="PRJ-001", area="AREA-001", createdAt=f"2026-12-26T10:{i}:00.000Z"))
    put(story, "TASK-040", **blank(type="작업", title="맨 처음 일의 다음", project="PRJ-001", area="AREA-001", links=["TASK-020"], rels={"TASK-020": "이어짐"}, createdAt="2026-12-27T10:00:00.000Z"))
    story.wait_for_selector('[data-open="AREA-001"]')
    ids = flow(story)
    assert "4개 더 보기" in story.inner_text('[data-open="AREA-001"]') and ids.index("TASK-020") < ids.index("TASK-040") < ids.index("TASK-029")
    assert "TASK-021" not in ids
    story.click('[data-open="AREA-001"]')
    assert {f"TASK-0{i}" for i in range(20, 30)} <= set(flow(story))


def test_notes_pointing_at_each_other_are_still_drawn(story):
    put(story, "ISSUE-001", links=["TASK-011"], rels={"TASK-011": "이어짐"})
    put(story, "NOTE-005", **blank(type="기록", title="떠도는 담당", project="PRJ-001", area="AREA-099"))
    story.wait_for_selector('#flow [data-id="NOTE-005"]')
    assert {"ISSUE-001", "TASK-011", "DEC-012"} <= set(flow(story))


def test_area_map_keeps_blocks_and_lines_apart(story):
    put(story, "AREA-002", **blank(type="담당", title="화면", project="PRJ-001"))
    for i in range(20, 26):
        put(story, f"TASK-0{i}", **blank(type="작업", title=f"아주 길어서 두 줄이 되고도 남는 작업의 제목 {i}", project="PRJ-001", area="AREA-002",
                                         links=["DEC-012", "TASK-011", "IDEA-012"][: i % 4], rels={"DEC-012": "이유"} if i % 4 else {}))
    story.wait_for_selector('#flow [data-id="TASK-025"]')
    put(story, "ASK-001", **blank(type="요청", title="공통 요청", quote="말", project="PRJ-001"))
    put(story, "TASK-030", **blank(type="작업", title="공통에서 나온 일", project="PRJ-001", links=["ASK-001", "TASK-025"], rels={"ASK-001": "이유"}))
    story.wait_for_selector('#flow [data-id="TASK-030"]')
    lines_stay_clear(story)
    blocks_stay_apart(story)


def test_side_lists_areas(story):
    rows = {t: (n, ids) for t, n, ids in side(story)}
    assert rows["AREA-001"][0] == "3" and set(rows["AREA-001"][1]) == {"ISSUE-001", "DEC-012", "TASK-011"}
    assert set(rows) == {"AREA-001"}
    story.click('#tree [data-id="TASK-011"]')
    assert story.inner_text("#note h2") == "묶어서 저장"


def test_area_is_edited_by_hand(story):
    put(story, "IDEA-011", project="PRJ-001")
    story.wait_for_selector('#flow [data-id="IDEA-011"]')
    for name, area in ((" 서 버", "AREA-001"), ("화면", "AREA-002"), ("", "")):
        story.locator('#flow [data-id="IDEA-011"]').first.click()
        story.click('[data-a="고치기"]')
        story.fill("#f-area", name)
        story.click("#ef .main")
        story.wait_for_function("a => S['IDEA-011'].area === a && document.getElementById('msg').textContent === '저장했습니다'", arg=area)
    assert story.evaluate("S['AREA-002'].project") == "PRJ-001"


def test_areas_and_relations_travel_to_the_pc_and_back(story, tmp_path):
    pc = Store(tmp_path / "vault")
    pc.save("문제", "PC 문제", "요약", "본문", "통합 기록 저장소", area="서버")
    r = transfer.load(pc, export(story))
    task = r.renumbered.get("TASK-011", "TASK-011")
    assert [n for *_, n in pc.areas("통합 기록 저장소")] == [4] and pc.newest("DEC-011") == "DEC-012"
    assert {how for *_, how in pc.open(task)[2]} >= {"해결한 문제", "이유"}
    pc.update(task, "PC에서 고침", "본문", rels={"DEC-011": "이어짐"})
    bring(story, transfer.dump(pc))
    assert story.evaluate("S['TASK-011'].rels['DEC-011']") == "이어짐"
    assert story.evaluate("Object.values(S).filter(n => n.type === '담당').length") == 1
    assert [c.id for c in transfer.load(pc, export(story)).conflicts] == ["PRJ-001"]      # 양쪽에서 따로 적은 프로젝트 설명


def rects(pg):
    return pg.evaluate("[...document.querySelectorAll('#flow .b')].map(b => { const r = b.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom, b.dataset.key] })")


def test_flow_direction_follows_the_screen(topics):
    at = {k: (x, y) for x, y, _, _, k in rects(topics)}
    top, head, one = at["TOPIC-001"], at["IDEA-012"], at["DEC-011"]
    assert top[0] < head[0] < one[0]
    if not wide(topics):
        assert top[1] < head[1] < one[1]
        assert topics.evaluate("(e => e.scrollWidth <= e.clientWidth)(document.getElementById('flow'))")


def test_blocks_never_overlap_and_lines_reach_them(topics):
    for i in range(20, 31):
        idea(topics, f"IDEA-0{i}", f"아주 길어서 두 줄이 되고도 남는 생각의 제목 {i}", "TOPIC-001", "TOPIC-002", at="06")
    topics.wait_for_selector('[data-open="TOPIC-001"]')
    topics.click('[data-open="TOPIC-001"]')
    blocks_stay_apart(topics)


def blocks_stay_apart(topics):
    all_ = rects(topics)
    for i, a in enumerate(all_):
        for b in all_[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (a, b)
    ends = topics.evaluate("""[...document.querySelectorAll('#flow path[data-t]')].map(p => { const m = p.getScreenCTM(), q = p.getPointAtLength(p.getTotalLength()).matrixTransform(m); return [p.dataset.t, q.x, q.y] })""")
    at = {r[4]: r for r in all_}
    for key, x, y in ends:
        assert abs(x - at[key][0]) < 3 and at[key][1] < y < at[key][3], key


def test_lines_never_pass_behind_blocks(topics):
    topic(topics, "TOPIC-003", "건강")
    for i in range(20, 24):
        idea(topics, f"IDEA-0{i}", f"생각 {i}", "TOPIC-002", at="06")
    idea(topics, "NOTE-001", "오래 앉아 허리가 아픔", "IDEA-011", "TOPIC-003", kind="기록", at="07")
    idea(topics, "NOTE-002", "깊은 곳의 기록", "LOG-011", "TOPIC-003", kind="기록", at="08")
    topics.wait_for_selector('#flow [data-id="NOTE-002"]')
    lines_stay_clear(topics)


def lines_stay_clear(topics):
    if not wide(topics):
        return
    box = {r[4]: r for r in rects(topics)}
    lines = topics.evaluate("""[...document.querySelectorAll('#flow path[data-t]')].map(p => { const m = p.getScreenCTM(), n = p.getTotalLength(), l = [];
        for (let d = 0; d <= n; d += 3) { const q = p.getPointAtLength(d).matrixTransform(m); l.push([q.x, q.y]) } return [p.dataset.f, p.dataset.t, l] })""")
    assert len(lines) > 12
    for a, b, points in lines:
        for k, (x0, y0, x1, y1, _) in box.items():
            assert k in (a, b) or not any(x0 + 1 < x < x1 - 1 and y0 + 1 < y < y1 - 1 for x, y in points), (a, b, k)


def side(pg):
    """왼쪽 메뉴의 나무 목록을 연다. 넓은 화면에서는 늘 열려 있다."""
    if not pg.locator("#tree").is_visible():
        pg.click("#menu")
    return pg.evaluate("[...document.querySelectorAll('#tree [data-topic]')].map(t => [t.dataset.topic, t.querySelector('small').textContent, [...t.nextElementSibling.querySelectorAll('[data-id]')].map(b => b.dataset.id)])")


def test_side_lists_notes_by_topic(topics):
    topic(topics, "TOPIC-003", "<b>건강</b>")
    idea(topics, "NOTE-001", "오래 앉아 허리가 아픔", "IDEA-011", "TOPIC-003", kind="기록", at="07")
    topics.wait_for_selector('#flow [data-id="NOTE-001"]')
    rows = {t: (n, ids) for t, n, ids in side(topics)}
    assert set(rows["TOPIC-001"][1]) == {"IDEA-012", "IDEA-011"} and rows["TOPIC-001"][0] == "2"
    assert rows["TOPIC-003"] == ("1", ["NOTE-001"]) and set(rows["none"][1]) == {"IDEA-001", "DEC-001"}
    assert "<b>건강</b>" in topics.inner_text("#tree")
    topics.click('#tree [data-topic="TOPIC-001"]')
    assert not topics.locator('#tree [data-id="IDEA-011"]').is_visible() and topics.locator('#tree [data-id="NOTE-001"]').is_visible()
    topics.click('#tree [data-id="NOTE-001"]')
    assert "오래 앉아" in topics.inner_text("#note h2") and topics.locator("#tree").is_visible() == wide(topics)
    assert topics.locator('#tree [data-id="NOTE-001"]').get_attribute("aria-current") == "true"


def test_side_opens_a_folded_block(topics):
    for i in range(20, 31):
        idea(topics, f"IDEA-0{i}", f"생각 {i}", "TOPIC-001", at="06")
    topics.wait_for_selector('[data-open="TOPIC-001"]')
    side(topics)
    assert "IDEA-011" not in flow(topics)
    topics.click('#tree [data-id="IDEA-011"]')
    topics.wait_for_timeout(300)
    block, stage = topics.locator('#flow [data-id="IDEA-011"]').first.bounding_box(), topics.locator("#stage").bounding_box()
    assert stage["y"] - 1 <= block["y"] and block["y"] + block["height"] <= stage["y"] + stage["height"] + 1


def test_side_can_be_narrowed(topics):
    if not wide(topics):
        return
    size = lambda: (topics.locator("nav").bounding_box()["width"], topics.locator("#stage").bounding_box()["width"])
    before = size()
    topics.click("#menu")
    after = size()
    assert after[0] < 80 < 200 < before[0] and after[1] > before[1] + 120 and not topics.locator("#tree").is_visible()
    topics.click("#v-list")
    assert topics.locator("#list").is_visible()
    topics.reload(wait_until="domcontentloaded")
    topics.wait_for_function("document.getElementById('empty').textContent !== '불러오는 중'")
    assert size()[0] < 80                                                   # 다시 열어도 그대로다
    topics.click("#menu")
    assert size() == before


def test_send_button_stays_clear_of_the_app_button(page):
    """Claude 앱은 화면 오른쪽 아래 구석에 댓글 버튼을 띄운다."""
    if not wide(page):
        return
    for width in (1024, 1100, 1400):
        page.set_viewport_size({"width": width, "height": 768})
        send = page.locator("#send").bounding_box()
        assert send["x"] + send["width"] <= width - 56, width


def test_colors_are_explained_and_shared(topics):
    if wide(topics):
        assert topics.locator("#key span").all_inner_texts() == ["주제", "아이디어", "동작방식", "결정", "작업", "진행"]
    color = topics.evaluate("getComputedStyle(document.querySelector('#flow [data-id=\"DEC-011\"] i')).backgroundColor")
    topics.click("#v-list")
    assert topics.evaluate("getComputedStyle(document.querySelector('#list [data-id=\"DEC-011\"] i')).backgroundColor") == color
    topics.click("#v-graph")
    assert "주제" in topics.inner_text("#key") if wide(topics) else True
    before = topics.inner_text("#zv")
    topics.click('[data-z="1"]')
    topics.wait_for_function("t => document.getElementById('zv').textContent !== t", arg=before)
    topics.click('[data-z="0"]')
    topics.wait_for_function("t => document.getElementById('zv').textContent === t", arg=before)


def test_note_shows_properties_with_links(topics):
    topics.locator('#flow [data-id="IDEA-012"]').first.click()
    props = topics.inner_text("#note dl")
    assert "아이디어" in props and "게임" in props and "LLM" in props and "2026" in props
    assert topics.locator('#note [data-id="TOPIC-001"]').count() == 1       # 표에 있으면 연결에서 되풀이하지 않는다
    topics.click('#note dl [data-id="TOPIC-002"]')
    assert topics.inner_text("#note h2") == "LLM"
    topics.click('#note [data-id="IDEA-012"]')
    assert "작은 모델" in topics.inner_text("#note")


def test_first_topic_is_visible_on_a_long_map(page):
    page.evaluate("l => claude.use('db').then(async db => { for (const i of l) await db.doc('notes/' + i).update({project: ''}) })", [n["id"] for n in NOTES])
    pane(page, "대화")
    topic(page, "TOPIC-001", "기록 도구")
    put(page, "IDEA-001", links=["TOPIC-001"])
    idea(page, "DEC-021", "아래쪽 결정", "IDEA-001", kind="결정", at="05")
    idea(page, "DEC-022", "맨 아래 결정", "IDEA-001", kind="결정", at="06")
    page.wait_for_selector('#flow [data-id="DEC-022"]')
    page.wait_for_timeout(300)
    block, stage = page.locator('#flow [data-id="TOPIC-001"]').bounding_box(), page.locator("#stage").bounding_box()
    assert stage["y"] <= block["y"] and block["y"] + block["height"] <= stage["y"] + stage["height"]


def test_map_can_be_moved_and_zoomed(topics):
    if not wide(topics):
        assert not topics.locator("[data-z]").first.is_visible()
        return
    before = rects(topics)[0]
    x, y = before[0] + 30, before[1] + 20
    topics.mouse.move(x, y)
    topics.mouse.down()
    topics.mouse.move(x + 90, y + 60, steps=4)
    topics.mouse.up()
    after = rects(topics)[0]
    assert round(after[0] - before[0]) == 90 and round(after[1] - before[1]) == 60
    assert topics.locator("#note").is_hidden()                              # 끌었을 때는 열지 않는다
    topics.click('[data-z="1"]')
    assert rects(topics)[0][2] - rects(topics)[0][0] > after[2] - after[0]
    put(topics, "IDEA-011", title="다른 기기에서 고침")
    topics.wait_for_function("document.getElementById('flow').innerText.includes('다른 기기에서 고침')")
    moved = rects(topics)[0]
    topics.click('[data-z="0"]')
    assert rects(topics)[0] != moved


def test_open_block_leaves_only_its_branch_bright(topics):
    topics.locator('#flow [data-id="DEC-011"]').first.click()
    lit = topics.evaluate("[...document.querySelectorAll('#flow .b.lit')].map(b => b.dataset.key)")
    assert {"DEC-011", "IDEA-012", "TOPIC-001"} <= set(lit) and "IDEA-011" not in lit and "LOG-011" not in lit
    topics.wait_for_timeout(300)
    assert topics.evaluate("getComputedStyle(document.querySelector('#flow .b.on svg path')).opacity") == "1"


@pytest.mark.parametrize("nid,which", [("TOPIC-001", 0), ("IDEA-012", 0), ("IDEA-012", -1), ("LOG-011", 0), ("HOW-002", 0), ("DEC-001", 0)])
def test_opened_block_stays_visible(topics, nid, which):
    here = topics.locator(f'#flow [data-id="{nid}"]').nth(which)
    here.click()
    topics.wait_for_timeout(400)
    block, note, stage = here.bounding_box(), topics.locator("#note").bounding_box(), topics.locator("#stage").bounding_box()
    assert block["y"] >= stage["y"] - 1 and block["x"] >= stage["x"] - 1
    assert block["y"] + block["height"] <= note["y"] + 1 or block["x"] + block["width"] <= note["x"] + 1


def test_long_topic_is_folded_with_a_count(topics):
    for i in range(20, 31):
        idea(topics, f"IDEA-0{i}", f"생각 {i}", "TOPIC-001", at="06")
    topics.wait_for_selector('[data-open="TOPIC-001"]')
    assert "5개 더 보기" in topics.inner_text('[data-open="TOPIC-001"]')
    topics.click('[data-open="TOPIC-001"]')
    assert {f"IDEA-0{i}" for i in range(20, 31)} <= set(flow(topics)) and "IDEA-011" in flow(topics)


def test_project_filter(topics):
    put(topics, "PRJ-002", **blank(type="프로젝트", title="여행"))
    topic(topics, "TOPIC-003", "여행지")
    idea(topics, "IDEA-013", "<img src=x>", "TOPIC-003", project="PRJ-002")
    topics.wait_for_function("document.querySelectorAll('#proj option').length === 3")
    pane(topics, "프로젝트")
    topics.select_option("#proj", "PRJ-002")
    assert flow(topics) == ["PRJ-002", "IDEA-013"] and topics.locator("img").count() == 0
    topics.fill("#q", "상인")
    assert "맞는 노트가 없습니다" in topics.inner_text("#list")
    topics.fill("#q", "")
    put(topics, "IDEA-013", links=["IDEA-012"])
    topics.click('#flow [data-id="IDEA-013"]')
    topics.click('#note .near[data-id="IDEA-012"]')
    assert topics.inner_text("#note h2") == "말하는 상인" and "IDEA-012" in flow(topics)       # 다른 칸의 노트를 누르면 그 칸으로 간다


def test_saving_puts_topics_on_notes(topics):
    send(topics, "상인이 손님을 기억하면 좋겠다", {"notes": [
        {"key": "a", "type": "아이디어", "title": "기억하는 상인", "topics": ["llm", "대화 기억", "게 임", "넷째"]},
        {"key": "b", "type": "결정", "title": "손님별로 저장", "links": ["a"], "topics": "문자열"},
        {"key": "c", "type": "주제", "title": "몰래 만든 주제"}]})
    links = topics.evaluate("S['IDEA-013'].links")
    assert links == ["TOPIC-002", "TOPIC-003"]                              # AI가 붙이는 주제는 둘까지만 받는다
    assert topics.evaluate("Object.values(S).filter(n => n.type === '주제').map(n => n.title)") == ["게임", "LLM", "대화 기억"]
    assert "3개 저장" in topics.inner_text("#msg")
    topics.click("#undo")
    topics.wait_for_function("!S['TOPIC-003'] && !S['IDEA-013'] && !!S['TOPIC-002']")


def test_old_notes_are_sorted_into_topics_and_undone(topics):
    before = topics.evaluate("JSON.stringify(S)")
    topics.evaluate("window.R = {topics: {'IDEA-001': ['기록 도구', 'llm', '생산성'], 'DEC-001': ['기록도구'], 'IDEA-999': ['x'], 'IDEA-011': ['y'], 'REQ-001': ['z']}}")
    topics.click("[data-sort]")
    topics.wait_for_function("document.getElementById('msg').textContent.includes('2개')")
    assert topics.evaluate("[S['IDEA-001'].links, S['DEC-001'].links, S['IDEA-011'].links]") == [["TOPIC-003", "TOPIC-002"], ["TOPIC-003"], ["TOPIC-001"]]
    assert topics.locator("[data-sort]").count() == 0 and topics.evaluate("Object.keys(S).filter(i => i.startsWith('TOPIC')).length") == 3
    topics.click("#undo")
    topics.wait_for_function("document.getElementById('msg').textContent === '되돌렸습니다'")
    assert json.loads(topics.evaluate("JSON.stringify(S)")) == json.loads(before)


def test_claude_is_asked_for_one_topic(topics):
    topics.evaluate("claude.use('sample').then(s => { const j = s.json; s.json = p => { window.ASKED = p; return j(p) } })")
    topics.evaluate("window.R = {topics: {}}")
    topics.click("[data-sort]")
    topics.wait_for_function("!!window.ASKED")
    sort = topics.evaluate("window.ASKED")
    send(topics, "김치 이야기", {"notes": []})
    for asked in (sort, topics.evaluate("window.ASKED")):
        assert "주제는 하나만" in asked and "1~3개" not in asked


def test_sorting_without_claude_changes_nothing(topics):
    before = topics.evaluate("JSON.stringify(S)")
    topics.click("[data-sort]")
    topics.wait_for_function("document.getElementById('msg').textContent.includes('Claude를 쓸 수 없')")
    assert topics.evaluate("JSON.stringify(S)") == before


def test_topics_are_edited_by_hand(topics):
    topics.locator('#flow [data-id="IDEA-012"]').first.click()
    topics.click('[data-a="고치기"]')
    assert topics.input_value("#f-topics") == "게임, LLM"
    topics.fill("#f-topics", "llm, 요리")
    topics.click("#ef .main")
    topics.wait_for_function("document.getElementById('msg').textContent === '저장했습니다'")
    assert topics.evaluate("S['IDEA-012'].links") == ["TOPIC-002", "TOPIC-003"] and topics.evaluate("S['TOPIC-003'].title") == "요리"


def test_deleted_topic_number_is_not_given_to_another_topic(topics):
    topics.evaluate("claude.use('db').then(db => db.doc('notes/TOPIC-002').delete())")
    topics.wait_for_function("!document.querySelector('#flow [data-id=\"TOPIC-002\"]')")
    send(topics, "요리 이야기", {"notes": [{"key": "a", "type": "아이디어", "title": "김치", "topics": ["요리"]}]})
    assert topics.evaluate("S['IDEA-013'].links") == ["TOPIC-003"]


def test_topics_travel_to_the_pc_and_back(topics, tmp_path):
    pc = Store(tmp_path / "vault")
    pc.save("아이디어", "PC 생각", "요약", "본문", topics=["LLM", "PC만의 주제"])
    r = transfer.load(pc, export(topics))
    assert pc.topics_of("IDEA-012") == ["게임", "LLM"] and not r.conflicts
    bring(topics, transfer.dump(pc))
    names = topics.evaluate("Object.values(S).filter(n => n.type === '주제').map(n => n.title)")
    assert sorted(names) == ["LLM", "PC만의 주제", "게임"]


def test_views_switch(page):
    seen = lambda: [page.locator(i).is_visible() for i in ("#flow", "#list")]
    assert seen() == [True, False]
    page.click("#v-list")
    assert seen() == [False, True]
    page.click("#v-graph")
    assert seen() == [False, False]
    page.click("#v-flow")
    assert seen() == [True, False]
    page.fill("#q", "검색")
    assert seen() == [False, True]
    page.fill("#q", "")
    assert seen() == [True, False]


def test_leaving_the_graph_draws_nothing_that_is_gone(page):
    page.click("#v-graph")
    page.wait_for_timeout(200)
    page.click("#v-flow")
    page.click("#p-talk")                                      # 점이 사라진 뒤에 남은 선을 그리면 오류가 난다
    page.evaluate("new Promise(f => requestAnimationFrame(() => requestAnimationFrame(f)))")
    assert page.locator("#p-talk").get_attribute("aria-pressed") == "true"
