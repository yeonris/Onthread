"""Moving notes between the artifact and the PC. Everything stays in temp folders."""
import copy
import json
from pathlib import Path

import pytest

import transfer
from store import Store, StoreError

OLD = json.loads((Path(__file__).parent / "docs/data/notes.json").read_text(encoding="utf-8"))       # the format from the time of development tracking
DATA = {"format": 2, "exportedAt": OLD["exportedAt"], "notes": list(transfer.check(OLD)[0].values())}
LATER = "2026-12-27T01:00:00.000Z"
LATEST = "2026-12-28T01:00:00.000Z"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "vault")


@pytest.fixture
def data():
    return copy.deepcopy(DATA)


def pick(data, nid):
    return next(n for n in data["notes"] if n["id"] == nid)


def change(data, nid, at=LATER, **fields):
    pick(data, nid).update(fields, updatedAt=at)
    return data


def files(store):
    return {p.name: p.read_bytes() for p in store.root.rglob("*.md")}


def by_id(data):
    return {n["id"]: n for n in data["notes"]}


def edit(store, nid, old, new):
    path = store.root / store._row(nid)["path"]
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_all_notes_arrive_and_export_is_the_same(store, data):
    r = transfer.load(store, data)
    assert len(r.new) == 21 and not r.conflicts
    assert by_id(transfer.dump(store)) == by_id(data)
    assert {n: how for n, _, _, how in store.open("REQ-002")[2] if how} == {"GOAL-001": "reason", "TASK-007": "result"}
    assert store.search("자동 저장")


def test_import_twice_changes_nothing(store, data):
    transfer.load(store, data)
    before = files(store)
    r = transfer.load(store, data)
    assert files(store) == before and len(r.same) == 21 and not r.new and not r.updated


def test_same_id_but_another_note_gets_a_new_number(store, data):
    mine = store.save("idea", "PC에서 적은 것", "PC 요약", "PC 본문")
    pick(data, "HOW-001")["links"] = ["IDEA-001"]
    assert mine == "IDEA-001"
    r = transfer.load(store, data)
    assert r.renumbered == {"IDEA-001": "IDEA-002"}
    out = by_id(transfer.dump(store))
    assert out["IDEA-001"]["title"] == "PC에서 적은 것" and out["IDEA-002"]["title"] == pick(data, "IDEA-001")["title"]
    assert out["HOW-001"]["links"] == ["IDEA-002"]
    before = files(store)
    transfer.load(store, data)                  # the new ID is remembered, so there is no copy
    assert files(store) == before


def test_renumbered_note_still_receives_changes(store, data):
    store.save("idea", "PC에서 적은 것", "PC 요약", "PC 본문")
    transfer.load(store, data)
    r = transfer.load(store, change(data, "IDEA-001", summary="폰에서 고침"))
    assert r.updated == ["IDEA-002"] and store._row("IDEA-002")["summary"] == "폰에서 고침"
    assert store._row("IDEA-001")["summary"] == "PC 요약"


def test_new_number_does_not_take_a_number_used_in_the_file(store, data):
    store.save("task", "PC 작업", "요약", "본문", "PC 프로젝트")
    r = transfer.load(store, data)
    assert r.renumbered["TASK-001"] == "TASK-010" and "TASK-002" not in r.renumbered


# ---------- the old format ----------
def test_old_file_becomes_decisions_and_keeps_everything(store):
    transfer.load(store, copy.deepcopy(OLD))
    out, old = by_id(transfer.dump(store)), by_id(OLD)
    assert set(out) == set(old)                                               # IDs stay, so links stay
    assert out["REQ-003"]["type"] == out["GOAL-001"]["type"] == "decision" and out["TASK-002"]["type"] == "task"
    req = out["REQ-003"]
    assert req["quote"] == old["REQ-003"]["quote"] and req["rels"] == {"GOAL-001": "reason"}
    assert req["body"] == f"완료 기준: {old['REQ-003']['doneWhen']}\n\n예전 상태: 진행중"
    done = next(n for n in OLD["notes"] if n["type"] == "작업" and n["evidence"])
    assert f"확인한 것: {done['evidence']}" in out[done["id"]]["body"] and "예전 상태: 완료" in out[done["id"]]["body"]
    assert out["DEC-001"] == {**{k: old["DEC-001"][k] for k in out["DEC-001"] if k in old["DEC-001"]}, "type": "decision", "area": "", "rels": {}}
    before = files(store)
    r = transfer.load(store, copy.deepcopy(OLD))                             # importing the old file again changes nothing
    assert files(store) == before and len(r.same) == 21


def test_unapproved_requirement_is_not_a_decision(store):
    old = copy.deepcopy(OLD)
    pick(old, "REQ-001")["status"] = "초안"
    pick(old, "REQ-002").update(id="CHG-001", type="변경제안", status="", parent="")
    transfer.load(store, old)
    out = by_id(transfer.dump(store))
    assert out["REQ-001"]["type"] == out["CHG-001"]["type"] == "idea" and "예전 상태: 초안" in out["REQ-001"]["body"]


# ---------- areas and relations ----------
def test_same_area_made_on_both_sides_becomes_one(store, data):
    mine = store.save("task", "PC 일", "요약", "본문", "통합 기록 저장소", area="화면")
    store.save("task", "다른 일", "요약", "본문", "다른 앱", area="서버")
    base = {**pick(data, "DEC-001"), "type": "area", "body": "", "quote": "", "links": [], "rels": {}}
    data["notes"] += [{**base, "id": "AREA-001", "title": "화 면", "summary": "화면"}, {**base, "id": "AREA-002", "title": "서버", "summary": "서버"}]
    pick(data, "HOW-001")["area"], pick(data, "HOW-002")["area"] = "AREA-001", "AREA-002"
    transfer.load(store, data)
    assert [(t, n) for _, t, n in store.areas("통합 기록 저장소")] == [("화면", 2), ("서버", 1)]
    assert store.area_of("HOW-001") == store.area_of(mine) == "화면"
    assert [(t, n) for _, t, n in store.areas("다른 앱")] == [("서버", 1)]        # the same name in another project is another area
    before = files(store)
    transfer.load(store, data)
    assert files(store) == before


def test_relations_follow_new_numbers(store, data):
    store.save("decision", "PC 결정", "요약", "본문")
    pick(data, "HOW-001").update(links=["IDEA-001", "DEC-001"], rels={"DEC-001": "reason"})
    transfer.load(store, data)
    out = by_id(transfer.dump(store))
    assert out["HOW-001"]["links"] == ["IDEA-001", "DEC-002"] and out["HOW-001"]["rels"] == {"DEC-002": "reason"}
    r = transfer.load(store, change(data, "HOW-001", rels={"DEC-001": "replaces"}))
    assert r.updated == ["HOW-001"] and store.newest("DEC-002") == "HOW-001"      # a changed relation alone counts as a change


def test_order_of_links_does_not_matter(store, data):
    pick(data, "HOW-001").update(links=["DEC-001", "IDEA-001"], rels={"DEC-001": "reason"})
    transfer.load(store, data)
    assert len(transfer.load(store, data).same) == 21


def test_same_topic_made_on_both_sides_becomes_one(store, data):
    mine = store.save("idea", "PC 생각", "요약", "본문", topics=["게임", "LLM"])
    base = {**pick(data, "DEC-001"), "type": "topic", "body": "", "project": "", "links": []}
    data["notes"] += [{**base, "id": "TOPIC-001", "title": "llm", "summary": "llm"}, {**base, "id": "TOPIC-002", "title": "요리", "summary": "요리"}]
    pick(data, "IDEA-001")["links"] = ["TOPIC-001", "TOPIC-002"]
    r = transfer.load(store, data)
    assert sorted(t for (t,) in store.db.execute("select title from notes where type='topic'")) == ["LLM", "게임", "요리"]
    assert store.topics_of(r.renumbered["IDEA-001"]) == ["LLM", "요리"] and store.topics_of(mine) == ["게임", "LLM"]
    assert len(list((store.root / "Topics").glob("*.md"))) == 3
    before = files(store)
    transfer.load(store, data)
    assert files(store) == before


def test_change_on_one_side_only(store, data):
    transfer.load(store, data)
    store.update("DEC-001", "PC에서 고친 요약", "PC에서 고친 본문")
    r = transfer.load(store, change(data, "IDEA-001", body="폰에서 고친 본문"))
    assert r.updated == ["IDEA-001"] and r.kept == ["DEC-001"] and not r.conflicts
    out = by_id(transfer.dump(store))
    assert out["IDEA-001"]["body"] == "폰에서 고친 본문" and out["DEC-001"]["summary"] == "PC에서 고친 요약"


def test_change_on_both_sides_is_only_listed(store, data):
    transfer.load(store, data)
    store.update("IDEA-001", "PC 요약", "PC 본문")
    change(data, "IDEA-001", LATEST, summary="폰 요약")
    before = files(store)
    r = transfer.load(store, data)
    assert [c.id for c in r.conflicts] == ["IDEA-001"] and files(store) == before
    transfer.load(store, data, prefer="vault")
    assert store._row("IDEA-001")["summary"] == "PC 요약"
    assert not transfer.load(store, data).conflicts       # a choice already made is not asked again


def test_prefer_file(store, data):
    transfer.load(store, data)
    store.update("IDEA-001", "PC 요약", "PC 본문")
    transfer.load(store, change(data, "IDEA-001", LATEST, summary="폰 요약"), prefer="file")
    assert store._row("IDEA-001")["summary"] == "폰 요약"


def test_change_made_by_hand_in_the_markdown_file(store, data):
    transfer.load(store, data)
    summary = pick(data, "IDEA-001")["summary"]
    edit(store, "IDEA-001", summary, "옵시디언에서 고침")
    assert transfer.load(store, data).kept == ["IDEA-001"]
    r = transfer.load(store, change(data, "IDEA-001", LATEST, summary="폰 요약"))
    assert [c.id for c in r.conflicts] == ["IDEA-001"]


def test_old_file_does_not_undo_newer_changes(store, data):
    old = copy.deepcopy(data)
    transfer.load(store, change(data, "IDEA-001", summary="새 요약"))
    r = transfer.load(store, old)
    assert [c.id for c in r.conflicts] == ["IDEA-001"] and store._row("IDEA-001")["summary"] == "새 요약"


def test_same_time_but_different_content_is_listed(store, data):
    transfer.load(store, data)
    pick(data, "HOW-001")["body"] = "시각은 같고 본문만 다름"
    assert [c.id for c in transfer.load(store, data).conflicts] == ["HOW-001"]


def test_two_vaults_keep_exchanging(tmp_path, data):
    """Two stores with different IDs can exchange notes back and forth without copies, and an edit on one side passes without a conflict."""
    a, b = Store(tmp_path / "a"), Store(tmp_path / "b")
    transfer.load(a, data)
    b.save("idea", "b의 생각", "b 요약", "b 본문")
    for _ in range(2):
        assert not transfer.load(b, transfer.dump(a)).conflicts
        assert not transfer.load(a, transfer.dump(b)).conflicts
    assert len(transfer.dump(a)["notes"]) == len(transfer.dump(b)["notes"]) == 22
    a.update("IDEA-001", "a에서 고침", "a 본문")
    assert transfer.load(b, transfer.dump(a)).updated == ["IDEA-002"]
    b.update("IDEA-002", "b에서 다시 고침", "b 본문")
    r = transfer.load(a, transfer.dump(b))
    assert r.updated == ["IDEA-001"] and not r.conflicts and a._row("IDEA-001")["summary"] == "b에서 다시 고침"


@pytest.mark.parametrize("bad", [
    {"type": "없는 종류"}, {"type": "목표"}, {"id": "DEC-001"}, {"id": "../x"}, {"createdAt": "어제"}, {"title": " "},
    {"links": "REQ-001"}, {"summary": "가" * 121}, {"body": None}, {"parent": "REQ-001"}, {"새 항목": 1}, {"body": "\ud800"},
    {"rels": {"REQ-001": "몰라"}}, {"rels": {"REQ-001": "reason"}}, {"rels": []}, {"area": "REQ-001"}])
def test_one_bad_note_writes_nothing(store, data, bad):
    pick(data, "GOAL-001").update(bad)
    with pytest.raises(StoreError):
        transfer.load(store, data)
    assert files(store) == {}


@pytest.mark.parametrize("bad", [[], {}, {"format": 3, "notes": []}, {"format": 2, "notes": {}}, {"format": 2, "notes": [3]}, {"format": 1, "notes": [3]}])
def test_wrong_file_is_rejected(store, bad):
    with pytest.raises(StoreError):
        transfer.load(store, bad)


def test_failure_in_the_middle_restores_files(store, data, monkeypatch):
    transfer.load(store, data)
    before, real, calls = files(store), Store._write, []

    def broken(self, *args):
        calls.append(1)
        if len(calls) == 3:
            raise OSError("디스크 오류")
        real(self, *args)
    for n in data["notes"]:
        n.update(summary="바뀜", updatedAt=LATER)
    monkeypatch.setattr(Store, "_write", broken)
    with pytest.raises(OSError):
        transfer.load(store, data)
    assert files(store) == before and Store(store.root)._row("IDEA-001")["summary"] != "바뀜"


def test_dry_run_writes_nothing(store, data):
    assert len(transfer.load(store, data, dry_run=True).new) == 21 and files(store) == {}


def test_every_field_survives_awkward_text(store, data):
    tricky = "첫 줄\n\n## 내용\n---\n가짜: 값\n---\n> 인용\n\\끝"
    change(data, "TASK-007", quote=tricky, body=tricky, title='따옴표 " : # [x]')
    change(data, "IDEA-001", body=tricky)
    transfer.load(store, data)
    assert by_id(transfer.dump(store)) == by_id(data)


def test_link_to_a_deleted_note_is_dropped_and_told(store, data):
    pick(data, "HOW-001").update(links=["IDEA-099"], rels={"IDEA-099": "reason"}, area="AREA-099")
    store_note = store.save("idea", "관계없는 PC 노트", "요약", "본문")
    r = transfer.load(store, data)
    assert r.dropped == [("HOW-001", "AREA-099"), ("HOW-001", "IDEA-099")] and store_note == "IDEA-001"
    out = by_id(transfer.dump(store))["HOW-001"]
    assert (out["links"], out["rels"], out["area"]) == ([], {}, "")


def test_notes_written_before_full_time_are_read(store, data):
    nid = store.save("idea", "예전 노트", "요약", "본문")
    path = store.root / store._row(nid)["path"]
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if not l.startswith(("created", "updated"))]
    path.write_text("\n".join([lines[0], "created: 2026-12-01", *lines[1:]]) + "\n", encoding="utf-8")
    note = by_id(transfer.dump(store))[nid]
    assert note["createdAt"] == note["updatedAt"] == "2026-12-01T00:00:00.000Z"
    transfer.load(store, transfer.dump(store))
    assert len(transfer.dump(store)["notes"]) == 1


def test_pc_notes_export_with_their_fields(store):
    old = store.save("decision", "직접 그리기", "요약", "본문", "앱")
    nid = store.save("decision", "공공데이터", "요약", "본문", "앱", area="화면", rels={old: "replaces"}, quote="그냥 공공데이타 쓰자", topics=["지도"])
    n = by_id(transfer.dump(store))[nid]
    assert (n["quote"], n["area"], n["links"], n["rels"]) == ("그냥 공공데이타 쓰자", "AREA-001", ["TOPIC-001", old], {old: "replaces"})
    assert set(n) == transfer.FIELDS and n["createdAt"].endswith("Z")


def test_command_line(tmp_path, capsys, data):
    src, dst, vault = tmp_path / "in.json", tmp_path / "out.json", ["--vault", str(tmp_path / "vault")]
    src.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert transfer.main(["import", str(src), "--dry-run", *vault]) == 0 and "21" in capsys.readouterr().out
    assert not list((tmp_path / "vault").rglob("*.md"))
    assert transfer.main(["import", str(src), *vault]) == 0
    assert transfer.main(["export", str(dst), *vault]) == 0
    assert by_id(json.loads(dst.read_text(encoding="utf-8"))) == by_id(data)
    Store(tmp_path / "vault").update("IDEA-001", "PC 요약", "PC")
    src.write_text(json.dumps(change(data, "IDEA-001", LATEST, summary="폰 요약"), ensure_ascii=False), encoding="utf-8")
    capsys.readouterr()
    assert transfer.main(["import", str(src), *vault]) == 1       # something is left to choose
    out = capsys.readouterr().out
    assert "IDEA-001" in out and "폰 요약" in out and "PC 요약" in out and "--prefer" in out
    src.write_text("{", encoding="utf-8")
    assert transfer.main(["import", str(src), *vault]) == 2
    other = tmp_path / "other.json"
    other.write_text('{"mine": 1}', encoding="utf-8")
    assert transfer.main(["export", str(other), *vault]) == 2 and other.read_text(encoding="utf-8") == '{"mine": 1}'


def test_requests_travel_but_old_files_never_had_them(tmp_path):
    a, b = Store(tmp_path / "a"), Store(tmp_path / "b")
    a.save("request", "크게", "크게 한다", "", "앱", quote="좀 크게해줘")
    data = transfer.dump(a)
    transfer.load(b, data)
    assert b.meta("ASK-001")["quote"] == "좀 크게해줘"
    old = {"format": 1, "notes": [{**{k: "" for k in transfer.OLD_FIELDS}, "id": "ASK-001", "type": "요청", "title": "x", "links": [],
                                   "createdAt": "2026-12-26T09:00:00.000Z", "updatedAt": "2026-12-26T09:00:00.000Z"}]}
    with pytest.raises(StoreError, match="unknown type"):
        transfer.check(old)


def korean(data):
    """A file with the same notes under Korean names."""
    from store import KOREAN
    back = {en: ko for ko, en in KOREAN.items()}
    for n in data["notes"]:
        n["type"], n["rels"] = back[n["type"]], {i: back[k] for i, k in n["rels"].items()}
    return data


def test_file_with_korean_names_is_the_same_notes(store, data):
    pick(data, "HOW-001").update(links=["DEC-001"], rels={"DEC-001": "reason"})
    r = transfer.load(store, korean(copy.deepcopy(data)))
    assert len(r.new) == 21 and by_id(transfer.dump(store)) == by_id(data)
    before = files(store)
    assert len(transfer.load(store, data).same) == 21 and files(store) == before
    changed = korean(change(copy.deepcopy(data), "HOW-001", rels={"DEC-001": "replaces"}))
    assert transfer.load(store, changed).updated == ["HOW-001"] and store.newest("DEC-001") == "HOW-001"


def test_unsorted_project_is_one_in_both_languages(store, data):
    mine = store.save("record", "PC 산책", "요약", "본문", "Unsorted")
    data["notes"].append({**pick(data, "PRJ-001"), "id": "PRJ-002", "type": "프로젝트", "title": "미분류", "createdAt": LATER})
    pick(data, "IDEA-001")["project"] = "PRJ-002"
    transfer.load(store, data)
    assert store._row("IDEA-001")["project"] == store._row(mine)["project"] == store.project_id("Unsorted")
