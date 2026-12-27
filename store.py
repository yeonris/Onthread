"""Markdown notes are the source. SQLite is a search index that can be rebuilt at any time."""
import contextlib
import datetime
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

import yaml

PREFIX = {"project": "PRJ", "area": "AREA", "topic": "TOPIC", "request": "ASK", "record": "NOTE", "idea": "IDEA", "mechanism": "HOW",
          "decision": "DEC", "issue": "ISSUE", "task": "TASK", "log": "LOG"}
FRAME = ("project", "area", "topic")       # types that group notes. Other notes carry them as an area or a topic
# Relations: (the other note seen from this one, this note seen from the other). artifact/index.html has the same names.
RELS = {"reason": ("reason", "result"), "solves": ("issue solved", "solved by"), "replaces": ("earlier version", "newer version"),
        "follows": ("earlier work", "later work")}
# Types and relations were first stored in Korean. They are converted to English when read. Same as KO in artifact/index.html.
KOREAN = {"프로젝트": "project", "담당": "area", "주제": "topic", "요청": "request", "기록": "record", "아이디어": "idea",
          "동작방식": "mechanism", "결정": "decision", "문제": "issue", "작업": "task", "진행": "log",
          "이유": "reason", "해결": "solves", "대체": "replaces", "이어짐": "follows"}
STRAY, OLD_STRAY = "Unsorted", "미분류"      # talk that belongs to no project. The page shows it in the talk pane
SCHEMA = 4
SUMMARY_MAX = 120
TOPIC_MAX, TOPIC_LEN = 3, 30        # topics per note, length of a topic or area name
BODY_MAX = 2000                    # most characters returned when a note is opened
NEAR_FROM, NEAR_EACH, NEAR_MAX = 3, 3, 5   # linked notes added to a search: from how many top results, how many each, how many in all
BUSY_WAIT = 3                      # longest wait for a file used by another session, in seconds
ID_RE = re.compile(r"[A-Z]+-\d+")


class StoreError(ValueError):
    pass


def tokens(text):
    """Cut Korean into two-character pieces, so a word is found whatever particle follows it (목표를/목표가)."""
    out = []
    for word in re.findall(r"[a-z0-9_]+|[가-힣]+", text.lower()):
        if "가" <= word[0] <= "힣" and len(word) > 1:
            out += [word[i:i + 2] for i in range(len(word) - 1)]
        else:
            out.append(word)
    return out


def one_line(text):
    return " ".join(str(text).split())


def now():
    """The time in the same shape as the artifact, such as 2026-12-26T06:55:00.000Z"""
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def steady(path, fn):
    """Windows briefly refuses a file that another session is reading or replacing. Retry until it is free."""
    end, pause = time.monotonic() + BUSY_WAIT, .005
    while True:
        try:
            return fn()
        except PermissionError as e:
            if time.monotonic() >= end:
                raise StoreError(f"another program is using the file {path.name}. Try again in a moment.") from e
            time.sleep(pause)
            pause = min(pause * 2, .1)


def read_note(path):
    return steady(path, lambda: path.read_text(encoding="utf-8"))


def safe_name(text):
    return one_line(re.sub(r'[\\/:*?"<>|#^\[\]]', " ", text))


def english(note):
    """Convert a note with Korean names to English ones. Covers relation fields in a file, and type and rels in an exported file."""
    if not isinstance(note, dict):
        return note
    name = lambda v: KOREAN.get(v, v) if isinstance(v, str) else v
    out = {}
    for k, v in note.items():
        new = name(k) if name(k) in RELS else k
        if new in out and new in RELS:          # someone wrote both names by hand
            out[new] = [x for part in (out[new], v) for x in (part if isinstance(part, list) else [part]) if x]
        else:
            out[new] = v
    if "type" in out:
        out["type"] = name(out["type"])
    if isinstance(out.get("rels"), dict):
        out["rels"] = {i: name(kind) for i, kind in out["rels"].items()}
    if out.get("type") == "project" and out.get("title") == OLD_STRAY:
        out["title"] = STRAY
    return out


def topic_key(name):
    """Topics or areas that differ only in case or spacing are the same. artifact/index.html has the same rule."""
    return "".join(str(name).split()).lower()


class Store:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._undo = None              # {file: earlier content}, only inside together()
        self.db = sqlite3.connect(self.root / ".index.db", check_same_thread=False, timeout=30)
        if self.db.execute("pragma user_version").fetchone()[0] != SCHEMA:
            self.db.executescript(f"""drop table if exists notes; drop table if exists links;
                drop table if exists fts; pragma user_version={SCHEMA};""")
        self.db.executescript("""
            create table if not exists notes(id text primary key, type text, title text,
                summary text, project text, area text, path text, mtime integer);
            create table if not exists links(src text, dst text, kind text, unique(src, dst));
            create index if not exists links_dst on links(dst);
            create virtual table if not exists fts using fts5(id unindexed, title, summary, body);
        """)
        self.sync()

    # ---------- files <-> index ----------
    def sync(self):
        """Bring files edited or deleted in Obsidian into the index."""
        if self._undo is not None:
            return                      # writing as a group. A commit here would release the lock on IDs
        known = dict(self.db.execute("select path, mtime from notes"))
        seen = set()
        for path in self.root.rglob("*.md"):
            rel = str(path.relative_to(self.root))
            if any(part.startswith(".") for part in Path(rel).parts):
                continue
            try:
                mtime = steady(path, path.stat).st_mtime_ns
                if known.get(rel) != mtime:
                    self._index(path, rel, mtime)
            except FileNotFoundError:           # another session deleted it during the scan
                continue
            seen.add(rel)
        for rel in set(known) - seen:
            row = self.db.execute("select id from notes where path=?", (rel,)).fetchone()
            if row:
                self._drop(row[0])
        self.db.commit()

    def _drop(self, nid):
        self.db.execute("delete from notes where id=?", (nid,))
        self.db.execute("delete from fts where id=?", (nid,))
        self.db.execute("delete from links where src=?", (nid,))

    def _parse(self, path):
        text = read_note(path)
        m = re.match(r"---\n(.*?)\n---\n?(.*)", text, re.S)
        if not m:
            return None, text
        try:
            meta = yaml.safe_load(m.group(1))
        except yaml.YAMLError:
            return None, text
        return (english(meta) if isinstance(meta, dict) else None), m.group(2).strip()

    def _index(self, path, rel, mtime):
        meta, body = self._parse(path)
        if not meta or not meta.get("id"):
            return                      # leave ordinary notes not made by this tool alone
        nid = str(meta["id"])
        self._drop(nid)
        links = dict.fromkeys(re.findall(r"\[\[(" + ID_RE.pattern + ")", read_note(path)), "")
        for kind in RELS:
            links.update(dict.fromkeys(ID_RE.findall(str(meta.get(kind) or "")), kind))
        links.pop(nid, None)
        project, area = (ID_RE.search(str(meta.get(k) or "")) for k in ("project", "area"))
        title, summary = str(meta.get("title", "")), str(meta.get("summary", ""))
        self.db.execute("insert into notes values(?,?,?,?,?,?,?,?)",
                        (nid, meta.get("type"), title, summary, project.group(0) if project else "",
                         area.group(0) if area else "", rel, mtime))
        self.db.execute("insert into fts values(?,?,?,?)",
                        (nid, *(" ".join(tokens(t)) for t in (title, summary, f"{meta.get('quote') or ''}\n{body}"))))
        self.db.executemany("insert or ignore into links values(?,?,?)", [(nid, d, k) for d, k in links.items()])

    def _row(self, nid):
        row = self.db.execute("select id,type,title,summary,project,area,path from notes "
                              "where id=?", (nid,)).fetchone()
        if not row:
            raise StoreError(f"there is no note {nid}. Check the ID with search_notes.")
        return dict(zip(("id", "type", "title", "summary", "project", "area", "path"), row))

    def _wikilink(self, nid):
        return f"[[{Path(self._row(nid)['path']).stem}]]"

    @contextlib.contextmanager
    def together(self):
        """Write several notes at once. If it fails halfway, roll back both files and index."""
        self.sync()
        self.db.execute("begin immediate")
        self._undo = {}
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            for path, old in self._undo.items():
                if old is None:
                    steady(path, lambda: path.unlink(missing_ok=True))
                else:
                    steady(path, lambda: path.write_bytes(old))
            raise
        finally:
            self._undo = None

    def _write(self, path, meta, body):
        if self._undo is not None and path not in self._undo:
            self._undo[path] = steady(path, path.read_bytes) if path.exists() else None
        path.parent.mkdir(parents=True, exist_ok=True)
        front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=10000)
        tmp = path.with_suffix(f".{secrets.token_hex(4)}.tmp")      # no clash when the same note is edited at once
        try:
            tmp.write_text(f"---\n{front}---\n\n{body.strip()}\n", encoding="utf-8")
            steady(path, lambda: os.replace(tmp, path))
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        self._index(path, str(path.relative_to(self.root)), steady(path, path.stat).st_mtime_ns)
        if self._undo is None:
            self.db.commit()

    def _next_id(self, kind):
        # Do not reuse the ID of a deleted note while a link still points to it. The link would lead to the wrong note.
        like = PREFIX[kind] + "-%"
        nums = [int(i.split("-")[1]) for (i,) in
                self.db.execute("select id from notes where id like ? union select dst from links where dst like ?", (like, like))]
        return f"{PREFIX[kind]}-{max(nums, default=0) + 1:03d}"

    def project_id(self, name, create=False):
        self.sync()
        name = STRAY if one_line(name) == OLD_STRAY else name
        row = self.db.execute("select id from notes where type='project' and (id=? or title=?)",
                              (name, one_line(name))).fetchone()
        if row:
            return row[0]
        if create:
            return self.save("project", name, name, "")
        names = [t for (t,) in self.db.execute("select title from notes where type='project'")]
        raise StoreError(f"there is no project '{name}'. Existing projects: {', '.join(names) or 'none'}")

    # ---------- topics ----------
    def topics(self):
        return self.db.execute("select id,title from notes where type='topic' order by id").fetchall()

    def topics_of(self, nid):
        names = dict(self.topics())
        return [names[i] for i in dict.fromkeys(ID_RE.findall(str(self.meta(nid).get("related") or ""))) if i in names]

    def _topic_names(self, names):
        clean = {}
        for name in names:
            name = one_line(name).lstrip("#").strip()
            if name:
                clean.setdefault(topic_key(name), name)
        if len(clean) > TOPIC_MAX or any(len(n) > TOPIC_LEN for n in clean.values()):
            raise StoreError(f"a note can have up to {TOPIC_MAX} topics, with names of up to {TOPIC_LEN} characters.")
        return clean

    def _topic_ids(self, clean):
        """Find an existing topic, or create it."""
        find = lambda k: next((i for i, t in self.topics() if topic_key(t) == k), None)
        out = []
        for k, name in clean.items():
            try:
                out.append(find(k) or self.save("topic", name, name, ""))
            except StoreError:                  # another session just created the same topic
                self.sync()
                if not find(k):
                    raise
                out.append(find(k))
        return out

    # ---------- areas ----------
    def areas(self, project):
        """The areas of a project and their note counts."""
        return self.db.execute("select a.id,a.title,(select count(*) from notes n where n.area=a.id) from notes a "
                               "where a.type='area' and a.project=? order by a.id", (self.project_id(project),)).fetchall()

    def area_of(self, nid):
        row = self.db.execute("select a.title from notes n join notes a on a.id=n.area where n.id=?", (nid,)).fetchone()
        return row[0] if row else ""

    @staticmethod
    def _area_name(name, kind, pid):
        name = one_line(name)
        if name and kind in FRAME:
            raise StoreError(f"a note of type {kind} cannot have an area.")
        if name and not pid:
            raise StoreError("an area belongs to a project. Give a project.")
        if len(name) > TOPIC_LEN:
            raise StoreError(f"an area name can have up to {TOPIC_LEN} characters.")
        return name

    def _area_id(self, name, pid):
        """Find an existing area, or create it."""
        find = lambda: next((i for i, t, _ in self.areas(pid) if topic_key(t) == topic_key(name)), None)
        try:
            return find() or self.save("area", name, name, "", pid)
        except StoreError:                      # another session just created the same area
            self.sync()
            if not find():
                raise
            return find()

    # ---------- links and relations ----------
    def _check_links(self, links, rels, nid=""):
        """{ID: relation} for all links. Empty if a link has no relation."""
        out = {**dict.fromkeys(links, ""), **{i: KOREAN.get(k, k) for i, k in (rels or {}).items()}}
        for i, kind in out.items():
            if kind and kind not in RELS:
                raise StoreError(f"unknown relation: {kind}. Use one of {', '.join(RELS)}.")
            if i == nid:
                raise StoreError("a note cannot be linked to itself.")
            if self._row(i)["type"] in FRAME and kind:
                raise StoreError(f"{i} [{self._row(i)['type']}] cannot be used with a relation.")
        return out

    def _put_links(self, meta, links):
        """Add to the existing links. A relation goes into the field with its name, the rest into related."""
        have = {}
        for kind in ("", *RELS):
            value = meta.pop(kind or "related", None) or []
            for link in value if isinstance(value, list) else [value]:
                m = ID_RE.search(str(link))
                have[m.group(0) if m else str(link)] = (kind, link)
        for i, kind in links.items():
            have[i] = (kind or have.get(i, ("",))[0], self._wikilink(i))
        for kind in ("", *RELS):
            found = [link for k, link in have.values() if k == kind]
            if found:
                meta[kind or "related"] = found

    def newest(self, nid):
        """The note in force that replaces this one. Empty if it was never replaced."""
        seen, at = {nid}, nid
        while True:
            row = self.db.execute("select n.id from links l join notes n on n.id=l.src where l.dst=? and l.kind='replaces' "
                                  "order by n.mtime desc, n.id desc", (at,)).fetchone()
            if not row or row[0] in seen:
                return at if at != nid else ""
            at = row[0]
            seen.add(at)

    def relation(self, nid, other):
        """What other means to nid. Empty for a link without a meaning."""
        if self.newest(nid) == other:
            return RELS["replaces"][1]
        rows = self.db.execute("select kind,0 from links where src=? and dst=? union all select kind,1 from links "
                               "where src=? and dst=?", (nid, other, other, nid)).fetchall()
        return ", ".join(dict.fromkeys(RELS[k][back] for k, back in rows if k))

    # ---------- saving ----------
    def _refuse_same(self, kind, title, pid):
        same = self.db.execute("select id from notes where type=? and title=? and project=?",
                               (kind, title, pid)).fetchone()
        if same:
            raise StoreError(f"this title already exists: {same[0]}. Open it and use update_note.")

    def save(self, kind, title, summary, body, project="", links=(), topics=(), area="", rels=None, quote=""):
        """rels is {ID: relation} and links even IDs missing from links. quote is the user's original words."""
        self.sync()
        kind = KOREAN.get(kind, kind)
        if kind not in PREFIX:
            raise StoreError(f"type must be one of {', '.join(PREFIX)}.")
        title, summary = one_line(title), one_line(summary)
        if kind == "project" and title == OLD_STRAY:
            title = STRAY
        if not title or not summary:
            raise StoreError("a title and a one-line summary are required.")
        if len(summary) > SUMMARY_MAX:
            raise StoreError(f"the summary can have up to {SUMMARY_MAX} characters (now {len(summary)}).")
        if kind == "request" and not quote.strip():
            raise StoreError("a request needs the user's words. Copy them into quote exactly, typos included.")
        if kind == "area" and not project:
            raise StoreError("an area needs a project.")
        names, area = self._topic_names(topics), self._area_name(area, kind, project)
        links = self._check_links(links, rels)
        pid = self.project_id(project, create=True) if project and kind not in ("project", "topic") else ""
        if names or area:                       # check first, so a refused note leaves no topic or area behind
            self._refuse_same(kind, title, pid)
        links.update(dict.fromkeys(self._topic_ids(names), ""))
        aid = self._area_id(area, pid) if area else ""
        self.db.execute("begin immediate")      # hold the lock until saved, so IDs do not clash with another session
        try:
            return self._save_locked(kind, title, summary, body, pid, aid, links, quote)
        except BaseException:
            self.db.rollback()
            raise

    def _save_locked(self, kind, title, summary, body, pid, aid, links, quote):
        self._refuse_same(kind, title, pid)
        nid = self._next_id(kind)
        meta = {"id": nid, "type": kind, "title": title, "summary": summary, "created": now()}
        meta["updated"] = meta["created"]
        if pid:
            meta["project"] = self._wikilink(pid)
        if aid:
            meta["area"] = self._wikilink(aid)
        self._put_links(meta, links)
        if quote.strip():
            meta["quote"] = quote.strip()
        self._write(self.note_path(nid, title, self.folder(kind, title, self._row(pid)["title"] if pid else "")), meta, body)
        return nid

    @staticmethod
    def folder(kind, title, project):
        return {"project": title, "topic": "Topics"}.get(kind, project)

    def note_path(self, nid, title, project):
        name = f"{nid} {safe_name(title)}"[:80].strip(" .")
        return self.root / (safe_name(project).strip(" .") or STRAY) / f"{name}.md"

    def update(self, nid, summary, body, topics=None, area=None, links=(), rels=None):
        """topics and area are kept if None and replaced if given. links and rels are added to the existing links."""
        self.sync()
        row = self._row(nid)
        if not one_line(summary) or len(one_line(summary)) > SUMMARY_MAX:
            raise StoreError(f"the summary must be one line of up to {SUMMARY_MAX} characters.")
        if topics is not None and row["type"] in FRAME:
            raise StoreError(f"a note of type {row['type']} cannot have topics.")
        names = None if topics is None else self._topic_names(topics)
        name = None if area is None else self._area_name(area, row["type"], row["project"])
        links = self._check_links(links, rels, nid)
        ids = None if names is None else self._topic_ids(names)
        aid = self._area_id(name, row["project"]) if name else ""
        path = self.root / row["path"]
        meta, _ = self._parse(path)
        meta.update(summary=one_line(summary), updated=now())
        if name is not None:
            meta.pop("area", None)
            if aid:
                meta["area"] = self._wikilink(aid)
        if ids is not None:
            old = meta.get("related") or []
            meta["related"] = [i for i in (old if isinstance(old, list) else [old]) if not re.search(r"\bTOPIC-\d", str(i))]
            links.update(dict.fromkeys(ids, ""))
        self._put_links(meta, links)
        self._write(path, meta, body)

    def meta(self, nid):
        return self._parse(self.root / self._row(nid)["path"])[0]

    def body(self, nid):
        return self._parse(self.root / self._row(nid)["path"])[1]

    # ---------- finding: a short list -> open only what is needed ----------
    def search(self, query, project="", limit=8, area=""):
        self.sync()
        aid = ""
        if area:
            if not project:
                raise StoreError("to search by area, give a project too.")
            here = self.areas(project)
            aid = next((i for i, t, _ in here if topic_key(t) == topic_key(area)), "")
            if not aid:
                raise StoreError(f"there is no area '{area}'. Existing areas: {', '.join(t for _, t, _ in here) or 'none'}")
        terms = list(dict.fromkeys(tokens(query)))
        if not terms:
            return []
        sql = ("select n.id,n.type,n.title,n.summary from fts join notes n on n.id=fts.id "
               "where fts match ?")
        args = [" OR ".join(f'"{t}"' for t in terms)]
        if project:
            sql += " and n.project=?"
            args.append(self.project_id(project))
        if aid:
            sql += " and n.area=?"
            args.append(aid)
        sql += " order by bm25(fts, 0, 5, 3, 1) limit ?"
        return self.db.execute(sql, (*args, max(1, min(limit, 20)))).fetchall()

    def nearby(self, found, project=""):
        """Notes linked directly to the notes found, even without the search words. The last column is the ID of the result they hang from.
        If a replaced note was found, the note in force comes first. Projects are linked to every note, so they are not followed.
        Topics and areas are followed only when the search found them directly."""
        pid = self.project_id(project) if project else ""
        top = [r[0] for r in found if r[1] != "project"][:NEAR_FROM]
        seen, out = {r[0] for r in found}, []
        pick = "select id,type,title,summary from notes where type not in ('project','area','topic') and (?='' or project=?) and "
        for src in top:
            for r in self.db.execute(pick + "id=?", (pid, pid, self.newest(src))).fetchall():
                if r[0] not in seen:
                    seen.add(r[0])
                    out.append((*r, src))
        for src in top:
            rows = self.db.execute(
                pick + "id in (select dst from links where src=? union select src from links where dst=?) "
                "order by mtime desc, id desc", (pid, pid, src, src)).fetchall()
            left = min(NEAR_EACH - sum(o[-1] == src for o in out), NEAR_MAX - len(out))
            new = [r for r in rows if r[0] not in seen][:left]
            seen.update(r[0] for r in new)
            out += [(*r, src) for r in new]
        return out

    def open(self, nid):
        self.sync()
        row = self._row(nid)
        _, body = self._parse(self.root / row["path"])
        near = self.db.execute(
            "select n.id,n.type,n.title from notes n join links l on (l.src=? and l.dst=n.id) or (l.dst=? and l.src=n.id) "
            "group by n.id order by max(l.kind) = '', n.mtime desc, n.id desc limit 15", (nid, nid)).fetchall()
        near = [(*n, self.relation(nid, n[0])) for n in near]
        return row, body, near
