"""아티팩트와 PC 사이에서 노트를 JSON 파일로 옮긴다. 사람이 터미널에서 실행한다.

같은 노트인지는 '번호@생성 시각'으로 안다. 번호를 바꿔 들인 노트는 원래 이름을 aka에 적어 두고,
마지막으로 양쪽이 같았던 내용의 지문을 synced에 적어 한쪽만 바뀐 것과 양쪽이 바뀐 것을 구분한다.
artifact/index.html에도 같은 규칙이 있다. 한쪽을 고치면 다른 쪽도 고친다.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from store import ID_RE, PREFIX, RELS, SUMMARY_MAX, Store, StoreError, english, now, one_line, topic_key

FORMAT = 2
TEXTS = ("type", "title", "summary", "body", "quote")
REFS = ("project", "area")
NAMES = {"title": "제목", "summary": "요약", "body": "내용", "quote": "내가 한 말", "type": "종류", "project": "프로젝트",
         "area": "담당", "links": "연결", "rels": "관계"}
FIELDS = {"id", *REFS, "links", "rels", "createdAt", "updatedAt", *TEXTS}
# 형식 1: 개발 추적이 있던 때의 파일. 읽을 때 지금 모양으로 바꾼다.
OLD_FIELDS = {"id", "project", "parent", "links", "createdAt", "updatedAt", "doneWhen", "evidence", "status", *TEXTS}
OLD_PREFIX = {"목표": "GOAL", "요구사항": "REQ", "변경제안": "CHG"}
OLD_STATUS = {"목표": ("초안", "진행중", "완료"), "요구사항": ("초안", "진행중", "완료"), "task": ("대기", "진행중", "확인대기", "완료")}
OLD_PARENT = {"요구사항": "목표", "task": "요구사항"}
TIME_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")

@dataclass
class Conflict:
    id: str
    title: str
    file: dict
    vault: dict

    def changed(self):
        flat = lambda v: sorted(v) if isinstance(v, list) else v
        return [k for k in NAMES if flat(self.file[k]) != flat(self.vault[k])]


@dataclass
class Result:
    new: list = field(default_factory=list)
    updated: list = field(default_factory=list)
    same: list = field(default_factory=list)
    kept: list = field(default_factory=list)             # PC에서만 바뀌어 그대로 둔 노트
    conflicts: list = field(default_factory=list)
    renumbered: dict = field(default_factory=dict)       # 파일의 번호 -> PC의 번호
    dropped: list = field(default_factory=list)          # 없는 노트를 가리켜 뺀 연결


# ---------- 노트 항목 <-> 마크다운 ----------
def show(value):
    """목록이나 관계를 사람이 읽을 한 줄로."""
    if isinstance(value, dict):
        value = [f"{kind} {i}" for i, kind in value.items()]
    return one_line(value if isinstance(value, str) else ", ".join(sorted(value)))[:200]


def render(meta, n, link):
    """노트 항목을 frontmatter와 본문으로. 이 도구가 모르는 frontmatter 항목은 남긴다."""
    meta = {k: v for k, v in meta.items() if k not in (*REFS, "related", "quote", *RELS)}
    meta.update({"id": n["id"], **{k: n[k] for k in ("type", "title", "summary")},
                 "created": meta.get("created") or n["createdAt"], "updated": n["updatedAt"]})
    for k in REFS:
        if n[k]:
            meta[k] = link(n[k])
    for kind in ("", *RELS):
        ids = [i for i in n["links"] if n["rels"].get(i, "") == kind]
        if ids:
            meta[kind or "related"] = [link(i) for i in ids]
    if n["quote"]:
        meta["quote"] = n["quote"]
    return meta, n["body"]


# ---------- PC 노트 읽기 ----------
def _time(value):
    value = str(value or "")
    return value if TIME_RE.fullmatch(value) else (value[:10] or "1970-01-01") + "T00:00:00.000Z"


def read(store, nid):
    meta, text = store._parse(store.root / store._row(nid)["path"])
    refs = lambda value: ID_RE.findall(str(value or ""))
    first = lambda k: (refs(meta.get(k)) or [""])[0]
    created = _time(meta.get("created"))
    rels = {i: kind for kind in RELS for i in refs(meta.get(kind)) if i != nid}
    related = meta.get("related") or []
    plain = [i for x in (related if isinstance(related, list) else [related]) for i in refs(x)[:1]]
    note = {"id": nid, "type": meta.get("type"), "title": str(meta.get("title") or ""),
            "summary": str(meta.get("summary") or ""), "body": text, "quote": str(meta.get("quote") or ""),
            **{k: first(k) for k in REFS}, "links": list(dict.fromkeys([*plain, *rels])), "rels": rels,
            "createdAt": created, "updatedAt": _time(meta.get("updated")) if meta.get("updated") else created}
    return note, list(meta.get("aka") or []), str(meta.get("synced") or "")


def digest(n):
    """양쪽이 같은 값을 내야 하는 내용 지문. 시각과 번호, 연결을 적은 순서는 넣지 않는다."""
    values = [*(n[k] for k in (*TEXTS, *REFS)), *sorted(f"{i} {n['rels'].get(i, '')}" for i in n["links"])]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:32]


def key(n):
    return f"{n['id']}@{n['createdAt']}"


def move(n, ids):
    """다른 노트를 가리키는 번호를 바꾼다. ids에 없는 번호는 그대로 둔다."""
    return {**n, **{k: ids.get(n[k], n[k]) for k in REFS}, "links": [ids.get(i, i) for i in n["links"]],
            "rels": {ids.get(i, i): kind for i, kind in n["rels"].items()}}


def dump(store):
    store.sync()
    order = list(PREFIX)
    rows = [read(store, i) for (i,) in store.db.execute("select id from notes").fetchall()]
    rows.sort(key=lambda r: (order.index(r[0]["type"]), r[0]["id"].split("-")[0], int(r[0]["id"].split("-")[1])))
    return {"format": FORMAT, "exportedAt": now(), "notes": [n for n, _, _ in rows],
            "aka": {n["id"]: aka for n, aka, _ in rows if aka},
            "synced": {n["id"]: s for n, _, s in rows if s}}


# ---------- 파일 확인 ----------
def upgrade(n):
    """형식 1의 노트를 지금 모양으로. 번호는 그대로 두고, 없어진 항목은 본문 끝에 적는다."""
    kind = n["type"]
    if kind in OLD_PREFIX:
        kind = "idea" if kind == "변경제안" or n["status"] == "초안" else "decision"
    body = "\n\n".join([*([n["body"]] if n["body"] else []), *(
        f"{name}: {n[k]}" for k, name in (("doneWhen", "완료 기준"), ("evidence", "확인한 것"), ("status", "예전 상태")) if n[k])])
    up = n["parent"]
    return {**{k: n[k] for k in FIELDS & OLD_FIELDS}, "type": kind, "body": body, "area": "",
            "links": list(dict.fromkeys([*n["links"], *([up] if up else [])])), "rels": {up: "reason"} if up else {}}


def check(data):
    """형식을 확인하고 정리한 노트를 돌려준다. 하나라도 틀리면 전부 거부한다."""
    if not isinstance(data, dict) or data.get("format") not in (1, FORMAT) or not isinstance(data.get("notes"), list):
        raise StoreError("통합 기록 저장소에서 내보낸 파일이 아닙니다.")
    old = data["format"] != FORMAT
    fields, prefix = (OLD_FIELDS, {**{k: PREFIX[k] for k in PREFIX if k not in ("area", "issue", "request")}, **OLD_PREFIX}) if old else (FIELDS, PREFIX)
    aka, synced = data.get("aka", {}), data.get("synced", {})
    if not (isinstance(aka, dict) and all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in aka.values())
            and isinstance(synced, dict) and all(isinstance(v, str) for v in synced.values())):
        raise StoreError("aka나 synced 형식이 잘못됐습니다.")
    notes = {}
    for i, raw in enumerate(data["notes"], 1):
        raw = english(raw)
        def need(ok, why):
            if not ok:
                raise StoreError(f"{i}번째 노트({raw.get('id') if isinstance(raw, dict) else '?'}): {why}")
        need(isinstance(raw, dict), "형식이 잘못됐습니다.")
        need(set(raw) == fields, f"항목이 다릅니다: {', '.join(sorted(set(raw) ^ fields))}")
        need(all(isinstance(raw[k], str) for k in fields - {"links", "rels"}), "글자가 아닌 항목이 있습니다.")
        need(isinstance(raw["links"], list) and all(isinstance(x, str) for x in raw["links"]), "links가 목록이 아닙니다.")
        need(old or isinstance(raw["rels"], dict) and all(k in raw["links"] and v in list(RELS) for k, v in raw["rels"].items()),
             "관계가 잘못됐습니다.")
        n = {k: v.replace("\r\n", "\n").replace("\r", "\n").strip() if isinstance(v, str) else dict(v) if k == "rels"
             else list(dict.fromkeys(v)) for k, v in raw.items()}
        n["title"], n["summary"] = one_line(n["title"]), one_line(n["summary"])
        try:
            json.dumps(n, ensure_ascii=False).encode()
        except UnicodeEncodeError:
            need(False, "저장할 수 없는 글자가 있습니다.")
        need(n["type"] in prefix, f"없는 종류: {n['type']}")
        ok = [prefix[n["type"]], *(OLD_PREFIX.values() if not old and n["type"] in ("decision", "idea") else [])]
        need(re.fullmatch(f"(?:{'|'.join(ok)})" + r"-\d+", n["id"]), "번호가 종류와 맞지 않습니다.")
        need(n["id"] not in notes, "번호가 겹칩니다.")
        need(n["title"], "제목이 없습니다.")
        need(len(n["summary"]) <= SUMMARY_MAX, f"요약이 {SUMMARY_MAX}자를 넘습니다.")
        need(not old or n["status"] in OLD_STATUS.get(n["type"], ("",)), f"없는 상태: {n.get('status')}")
        for k in ("createdAt", "updatedAt"):
            need(TIME_RE.fullmatch(n[k]), f"{k} 형식이 잘못됐습니다.")
        notes[n["id"]] = n
    for n in notes.values():
        kind = lambda i: notes[i]["type"] if i in notes else ""
        if old and n["parent"] and (n["type"] not in OLD_PARENT or kind(n["parent"]) not in ("", OLD_PARENT[n["type"]])):
            raise StoreError(f"{n['id']}의 상위 항목이 잘못됐습니다: {n['parent']}")
        for k in () if old else REFS:
            if kind(n[k]) not in ("", k):
                raise StoreError(f"{n['id']}의 {NAMES[k]}이 잘못됐습니다: {n[k]}")
        if old and kind(n["project"]) not in ("", "project"):
            raise StoreError(f"{n['id']}의 프로젝트가 잘못됐습니다: {n['project']}")
    if old:
        notes = {i: upgrade(n) for i, n in notes.items()}
    return notes, aka, synced


# ---------- 가져오기 ----------
def match(notes, aka, mine):
    """파일의 번호 -> PC의 번호. PC에 없는 노트는 빠진다."""
    known = {k: i for i, (n, names, _) in mine.items() for k in (key(n), *names)}
    ids = {}
    for i, n in notes.items():
        hit = next((known[k] for k in (key(n), *aka.get(i, [])) if k in known), None)
        if hit and hit not in ids.values():
            ids[i] = hit
    # 시각이 달라도 이름이 같은 프로젝트와 주제, 같은 프로젝트의 담당은 한 노트로 본다. 담당은 프로젝트를 먼저 맞춘 뒤에 본다.
    for kind in ("project", "topic", "area"):
        same = lambda n, pid="": (n["title"] if kind == "project" else topic_key(n["title"]), pid if kind == "area" else "")
        free = {same(n, n["project"]): i for i, (n, _, _) in mine.items() if n["type"] == kind and i not in ids.values()}
        for i, n in notes.items():
            k = same(n, ids.get(n["project"], "?"))
            if i not in ids and n["type"] == kind and k in free:
                ids[i] = free.pop(k)
    return ids


def newer(theirs, ours, their_base, our_base, ids):
    """어느 쪽을 쓸지: file, vault, 또는 둘 다 바뀌어 고를 수 없으면 빈칸."""
    back = {v: k for k, v in ids.items()}
    moved, returned = digest(move(theirs, ids)), digest(move(ours, back))
    if digest(ours) == our_base or returned == their_base:       # PC는 마지막으로 맞춘 뒤 그대로다
        return "file" if theirs["updatedAt"] > ours["updatedAt"] else ""
    if moved == our_base or digest(theirs) == their_base:         # 파일 쪽이 그대로다
        return "vault"
    return ""


def plan(store, data, prefer=""):
    notes, aka, synced = check(data)
    mine = {i: read(store, i) for (i,) in store.db.execute("select id from notes").fetchall()}
    ids, r, writes = match(notes, aka, mine), Result(), {}
    top = {p: max([int(i.split("-")[1]) for i in (*mine, *notes) if i.startswith(p + "-")], default=0) for p in (*PREFIX.values(), *OLD_PREFIX.values())}
    known, taken = set(ids), set(mine)
    for i in notes:
        if i in ids:
            continue
        ids[i] = i
        if i in taken:
            p = i.split("-")[0]
            top[p] += 1
            ids[i] = r.renumbered[i] = f"{p}-{top[p]:03d}"
        taken.add(ids[i])
    for i, raw in notes.items():
        gone = [x for x in dict.fromkeys((*(raw[k] for k in REFS), *raw["links"])) if x and x not in ids]
        r.dropped += [(i, x) for x in gone]
        theirs = {**raw, **{k: "" if raw[k] in gone else raw[k] for k in REFS}, "links": [x for x in raw["links"] if x not in gone],
                  "rels": {x: kind for x, kind in raw["rels"].items() if x not in gone}}
        nid, moved = ids[i], {**move(theirs, ids), "id": ids[i]}
        own = key(mine[nid][0] if i in known else {**raw, "id": nid})
        names = [k for k in (key(raw), *aka.get(i, [])) if k != own]
        if i not in known:
            r.new.append(nid)
            writes[nid] = (moved, names, digest(moved))
            continue
        ours, old_names, base = mine[nid]
        names = list(dict.fromkeys([*old_names, *names]))
        if digest(moved) == digest(ours):
            r.same.append(nid)
            pick, base = "vault", digest(ours)
        else:
            pick = newer(theirs, ours, synced.get(i, ""), base, ids)
            if pick == "vault":
                r.kept.append(nid)
            elif not pick and prefer:
                pick, base = prefer, digest(moved)       # 고른 뒤에는 같은 파일로 다시 묻지 않는다
                (r.updated if prefer == "file" else r.kept).append(nid)
            elif not pick:
                r.conflicts.append(Conflict(nid, ours["title"], moved, ours))
            else:
                r.updated.append(nid)
        if pick == "file":
            writes[nid] = (moved, names, digest(moved))
        elif (names, base) != (old_names, mine[nid][2]):
            writes[nid] = (None, names, base)
    return r, writes


def load(store, data, prefer="", dry_run=False):
    if dry_run:
        store.sync()
        return plan(store, data, prefer)[0]
    with store.together():
        r, writes = plan(store, data, prefer)
        paths = {}
        for nid, (n, _, _) in writes.items():
            if n and nid in r.new:
                project = writes.get(n["project"], (None,))[0]
                folder = project["title"] if project else store._row(n["project"])["title"] if n["project"] else ""
                paths[nid] = store.note_path(nid, n["title"], store.folder(n["type"], n["title"], folder))
            else:
                paths[nid] = store.root / store._row(nid)["path"]
        link = lambda i: f"[[{paths[i].stem}]]" if i in paths else store._wikilink(i)
        for nid, (n, names, base) in writes.items():
            meta, body = ({}, "") if nid in r.new else store._parse(paths[nid])
            if n:
                meta, body = render(meta, n, link)
            if names:
                meta["aka"] = names
            if base:
                meta["synced"] = base
            store._write(paths[nid], meta, body)
    return r


# ---------- 명령 ----------
def report(r, dry_run):
    print(f"{'미리 보기. ' if dry_run else ''}새로 {len(r.new)}, 바뀜 {len(r.updated)}, 같음 {len(r.same)}, "
          f"PC 쪽 유지 {len(r.kept)}, 고를 것 {len(r.conflicts)}")
    for old, new in r.renumbered.items():
        print(f"  번호 바꿈: {old} → {new} (PC의 {old}은 다른 노트)")
    for nid in r.updated:
        print(f"  바뀜: {nid}")
    for nid, gone in r.dropped:
        print(f"  연결 뺌: {nid} → {gone} (없는 노트)")
    for c in r.conflicts:
        print(f"\n고를 것: {c.id} {c.title}")
        for k in c.changed():
            print(f"  {NAMES[k]}\n    파일: {show(c.file[k])}"
                  f"\n    PC:   {show(c.vault[k])}")
    if r.conflicts:
        print("\n양쪽이 달라 바꾸지 않았습니다. 모두 파일 쪽으로 하려면 --prefer file, PC 쪽으로 하려면 --prefer vault를 붙여 다시 실행하세요.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="아티팩트와 PC 사이에서 노트를 옮긴다.")
    ap.add_argument("command", choices=["import", "export"])
    ap.add_argument("file", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="쓰지 않고 무엇이 바뀌는지만 본다")
    ap.add_argument("--prefer", choices=["file", "vault"], default="", help="양쪽이 바뀐 노트에서 쓸 쪽")
    ap.add_argument("--vault", default=os.environ.get("GOAL_MEMORY_DIR", "~/goal-memory-vault"))
    a = ap.parse_args(argv)
    try:
        if a.command == "import":
            data = json.loads(a.file.read_text(encoding="utf-8-sig"))
            r = load(Store(a.vault), data, a.prefer, a.dry_run)
            report(r, a.dry_run)
            return 1 if r.conflicts else 0
        if a.file.exists():
            check(json.loads(a.file.read_text(encoding="utf-8-sig")))       # 다른 파일을 덮어쓰지 않는다
        data, tmp = dump(Store(a.vault)), a.file.with_name(a.file.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, a.file)
        print(f"노트 {len(data['notes'])}개를 내보냈습니다: {a.file}")
        return 0
    except (OSError, ValueError) as e:
        print(f"중단했습니다: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
