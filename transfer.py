"""Move notes between the artifact and the PC as a JSON file. Run by a person in a terminal.

A note is recognised by 'ID@creation time'. A note that got a new ID keeps its original name in aka.
synced holds a digest of the content when both sides last matched, to tell a change on one side from a change on both.
artifact/index.html has the same rules. Change both together.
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
NAMES = {"title": "Title", "summary": "Summary", "body": "Content", "quote": "What I said", "type": "Type", "project": "Project",
         "area": "Area", "links": "Links", "rels": "Relations"}
FIELDS = {"id", *REFS, "links", "rels", "createdAt", "updatedAt", *TEXTS}
# Format 1: files from the time of development tracking. Converted to the current shape when read.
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
    kept: list = field(default_factory=list)             # notes changed only on the PC and left as they are
    conflicts: list = field(default_factory=list)
    renumbered: dict = field(default_factory=dict)       # ID in the file -> ID on the PC
    dropped: list = field(default_factory=list)          # links dropped because the note does not exist


# ---------- note fields <-> markdown ----------
def show(value):
    """A list or relations as one readable line."""
    if isinstance(value, dict):
        value = [f"{kind} {i}" for i, kind in value.items()]
    return one_line(value if isinstance(value, str) else ", ".join(sorted(value)))[:200]


def render(meta, n, link):
    """Turn note fields into frontmatter and body. Frontmatter fields this tool does not know are kept."""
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


# ---------- reading PC notes ----------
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
    """A digest of the content that must be equal on both sides. Leaves out times, the ID and the order of links."""
    values = [*(n[k] for k in (*TEXTS, *REFS)), *sorted(f"{i} {n['rels'].get(i, '')}" for i in n["links"])]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:32]


def key(n):
    return f"{n['id']}@{n['createdAt']}"


def move(n, ids):
    """Change the IDs that point to other notes. IDs missing from ids stay."""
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


# ---------- checking a file ----------
def upgrade(n):
    """Turn a format 1 note into the current shape. The ID stays, and removed fields go at the end of the body."""
    kind = n["type"]
    if kind in OLD_PREFIX:
        kind = "idea" if kind == "변경제안" or n["status"] == "초안" else "decision"
    body = "\n\n".join([*([n["body"]] if n["body"] else []), *(
        f"{name}: {n[k]}" for k, name in (("doneWhen", "완료 기준"), ("evidence", "확인한 것"), ("status", "예전 상태")) if n[k])])
    up = n["parent"]
    return {**{k: n[k] for k in FIELDS & OLD_FIELDS}, "type": kind, "body": body, "area": "",
            "links": list(dict.fromkeys([*n["links"], *([up] if up else [])])), "rels": {up: "reason"} if up else {}}


def check(data):
    """Check the format and return cleaned notes. One wrong note refuses the whole file."""
    if not isinstance(data, dict) or data.get("format") not in (1, FORMAT) or not isinstance(data.get("notes"), list):
        raise StoreError("this file was not exported from Onthread.")
    old = data["format"] != FORMAT
    fields, prefix = (OLD_FIELDS, {**{k: PREFIX[k] for k in PREFIX if k not in ("area", "issue", "request")}, **OLD_PREFIX}) if old else (FIELDS, PREFIX)
    aka, synced = data.get("aka", {}), data.get("synced", {})
    if not (isinstance(aka, dict) and all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in aka.values())
            and isinstance(synced, dict) and all(isinstance(v, str) for v in synced.values())):
        raise StoreError("aka or synced has the wrong format.")
    notes = {}
    for i, raw in enumerate(data["notes"], 1):
        raw = english(raw)
        def need(ok, why):
            if not ok:
                raise StoreError(f"note {i} ({raw.get('id') if isinstance(raw, dict) else '?'}): {why}")
        need(isinstance(raw, dict), "wrong format.")
        need(set(raw) == fields, f"fields do not match: {', '.join(sorted(set(raw) ^ fields))}")
        need(all(isinstance(raw[k], str) for k in fields - {"links", "rels"}), "a field is not text.")
        need(isinstance(raw["links"], list) and all(isinstance(x, str) for x in raw["links"]), "links is not a list.")
        need(old or isinstance(raw["rels"], dict) and all(k in raw["links"] and v in list(RELS) for k, v in raw["rels"].items()),
             "wrong relation.")
        n = {k: v.replace("\r\n", "\n").replace("\r", "\n").strip() if isinstance(v, str) else dict(v) if k == "rels"
             else list(dict.fromkeys(v)) for k, v in raw.items()}
        n["title"], n["summary"] = one_line(n["title"]), one_line(n["summary"])
        try:
            json.dumps(n, ensure_ascii=False).encode()
        except UnicodeEncodeError:
            need(False, "it has characters that cannot be saved.")
        need(n["type"] in prefix, f"unknown type: {n['type']}")
        ok = [prefix[n["type"]], *(OLD_PREFIX.values() if not old and n["type"] in ("decision", "idea") else [])]
        need(re.fullmatch(f"(?:{'|'.join(ok)})" + r"-\d+", n["id"]), "the ID does not match the type.")
        need(n["id"] not in notes, "this ID appears twice.")
        need(n["title"], "the title is missing.")
        need(len(n["summary"]) <= SUMMARY_MAX, f"the summary is longer than {SUMMARY_MAX} characters.")
        need(not old or n["status"] in OLD_STATUS.get(n["type"], ("",)), f"unknown status: {n.get('status')}")
        for k in ("createdAt", "updatedAt"):
            need(TIME_RE.fullmatch(n[k]), f"{k} has the wrong format.")
        notes[n["id"]] = n
    for n in notes.values():
        kind = lambda i: notes[i]["type"] if i in notes else ""
        if old and n["parent"] and (n["type"] not in OLD_PARENT or kind(n["parent"]) not in ("", OLD_PARENT[n["type"]])):
            raise StoreError(f"{n['id']} has a wrong parent: {n['parent']}")
        for k in () if old else REFS:
            if kind(n[k]) not in ("", k):
                raise StoreError(f"{n['id']} has a wrong {k}: {n[k]}")
        if old and kind(n["project"]) not in ("", "project"):
            raise StoreError(f"{n['id']} has a wrong project: {n['project']}")
    if old:
        notes = {i: upgrade(n) for i, n in notes.items()}
    return notes, aka, synced


# ---------- importing ----------
def match(notes, aka, mine):
    """ID in the file -> ID on the PC. Notes missing on the PC are left out."""
    known = {k: i for i, (n, names, _) in mine.items() for k in (key(n), *names)}
    ids = {}
    for i, n in notes.items():
        hit = next((known[k] for k in (key(n), *aka.get(i, [])) if k in known), None)
        if hit and hit not in ids.values():
            ids[i] = hit
    # Projects and topics with the same name, and areas in the same project, are one note even if created at different times. Projects are matched before areas.
    for kind in ("project", "topic", "area"):
        same = lambda n, pid="": (n["title"] if kind == "project" else topic_key(n["title"]), pid if kind == "area" else "")
        free = {same(n, n["project"]): i for i, (n, _, _) in mine.items() if n["type"] == kind and i not in ids.values()}
        for i, n in notes.items():
            k = same(n, ids.get(n["project"], "?"))
            if i not in ids and n["type"] == kind and k in free:
                ids[i] = free.pop(k)
    return ids


def newer(theirs, ours, their_base, our_base, ids):
    """Which side to use: file, vault, or empty if both changed and neither can be chosen."""
    back = {v: k for k, v in ids.items()}
    moved, returned = digest(move(theirs, ids)), digest(move(ours, back))
    if digest(ours) == our_base or returned == their_base:       # the PC has not changed since the last match
        return "file" if theirs["updatedAt"] > ours["updatedAt"] else ""
    if moved == our_base or digest(theirs) == their_base:         # the file side has not changed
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
                pick, base = prefer, digest(moved)       # once chosen, the same file does not ask again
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


# ---------- commands ----------
def report(r, dry_run):
    print(f"{'Preview. ' if dry_run else ''}New {len(r.new)}, changed {len(r.updated)}, same {len(r.same)}, "
          f"kept on PC {len(r.kept)}, to choose {len(r.conflicts)}")
    for old, new in r.renumbered.items():
        print(f"  New ID: {old} → {new} ({old} on the PC is another note)")
    for nid in r.updated:
        print(f"  Changed: {nid}")
    for nid, gone in r.dropped:
        print(f"  Link dropped: {nid} → {gone} (no such note)")
    for c in r.conflicts:
        print(f"\nTo choose: {c.id} {c.title}")
        for k in c.changed():
            print(f"  {NAMES[k]}\n    File: {show(c.file[k])}"
                  f"\n    PC:   {show(c.vault[k])}")
    if r.conflicts:
        print("\nThese notes differ on both sides and were not changed. Run again with --prefer file to use the file for all, or --prefer vault to keep the PC version.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Move notes between the page and the PC.")
    ap.add_argument("command", choices=["import", "export"])
    ap.add_argument("file", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="only show what would change")
    ap.add_argument("--prefer", choices=["file", "vault"], default="", help="which side to use for notes changed on both")
    ap.add_argument("--vault", default=os.environ.get("GOAL_MEMORY_DIR", "~/goal-memory-vault"))
    a = ap.parse_args(argv)
    try:
        if a.command == "import":
            data = json.loads(a.file.read_text(encoding="utf-8-sig"))
            r = load(Store(a.vault), data, a.prefer, a.dry_run)
            report(r, a.dry_run)
            return 1 if r.conflicts else 0
        if a.file.exists():
            check(json.loads(a.file.read_text(encoding="utf-8-sig")))       # never overwrite some other file
        data, tmp = dump(Store(a.vault)), a.file.with_name(a.file.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, a.file)
        print(f"Exported notes: {len(data['notes'])} → {a.file}")
        return 0
    except (OSError, ValueError) as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
