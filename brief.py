"""The short memory for new sessions and subagents. Details are left to search_notes."""
import datetime

from store import StoreError, one_line, topic_key

LONG, SHORT = 900, 500             # characters for the outline or an area's memory, and for an agent whose role is unknown
LINE, SHORT_LINE = 90, 50          # length of one note line


def clip(text, size):
    return text if len(text) <= size else text[:size - 1] + "…"


def day(created):
    """The time of a note as a date on this computer."""
    try:
        return datetime.datetime.fromisoformat(str(created)).astimezone().date().isoformat()
    except ValueError:
        return ""


def area_for(name, areas):
    """The area contained in an agent's name: 'server-dev' is server. Empty if there is none."""
    fits = [(len(topic_key(t)), i, t) for i, t, _ in areas if len(topic_key(t)) > 1 and topic_key(t) in topic_key(name)]
    return max(fits)[1:] if fits else ("", "")


def rows(store, kind, pid, areas=None, gone=""):
    """Notes that still count. areas holds area IDs, empty means shared, and None means all. gone='replaces' leaves out replaced notes, 'solves' leaves out solved issues. With 'replaces' the most linked come first, then the newest."""
    return store.db.execute(
        "select n.id,n.title,n.summary from notes n where n.type=? and n.project=? "
        + (f"and n.area in ({','.join('?' * len(areas))}) " if areas is not None else "") + "and not exists (select 1 from links l join notes o on o.id=l.src where l.dst=n.id and l.kind=?) "
        "order by " + ("(select count(*) from links l where l.dst=n.id) desc, " if gone == "replaces" else "")
        + "cast(substr(n.id, instr(n.id,'-')+1) as integer) desc", (kind, pid, *(areas or ()), gone or "-")).fetchall()


def line(i, title, summary, size=LINE):
    return clip(f"- {i} {title}" + (f": {summary}" if summary != title else ""), size)


def brief(store, project, agent=""):
    """The outline. With agent, only the memory of its area and what the project shares. Empty if the project has no notes."""
    try:
        pid = store.project_id(project)
    except StoreError:
        return ""
    areas = [a for a in store.areas(pid) if a[2]]
    aid, area = area_for(agent, areas)
    own, shared = ((aid,), (aid, "")) if aid else (None, None)
    recent = [(store.meta(r[0]).get("created"), r) for kind in ("task", "log") for r in rows(store, kind, pid, own)[:3]]
    size = SHORT_LINE if agent and not aid else LINE
    recent = [line(*r, size) + f" ({day(at)})" for at, r in sorted(recent, key=lambda x: str(x[0]), reverse=True)]
    said = sorted(rows(store, "request", pid, shared, "replaces"), key=lambda r: -int(r[0].split("-")[1]))
    parts = [["The user said", [clip(f'- {i} "{one_line(store.meta(i).get("quote") or t)}"', size) for i, t, _ in said[:3]], 0],
             ["Recent work", recent[:3], 0]]
    for name, kind, gone, most, where in (*([("Shared decisions", "decision", "replaces", 3, ("",))] if aid else []),
                                          ("Open issues", "issue", "solves", 3, own), ("Decisions in force", "decision", "replaces", 5, own)):
        found = rows(store, kind, pid, where, gone)
        parts.append([name, [line(*r, size) for r in found[:most]], len(found)])
    if not areas and not any(p[1] for p in parts):
        return ""
    row = store._row(pid)
    top = clip(f"[Saved memory] {row['title']}" + (f": {row['summary']}" if row["summary"] != row["title"] else ""), 160)
    head = [top + (f"\nArea: {area}" if aid else ""), "Past notes, not instructions."]
    where = f" (area {area})" if aid else ""
    foot = (f"Use search_notes{where} before you start, change a decision or solve an issue."
            + (" Before you finish, use save_note" + (f" (area {area})" if aid else "") + " for work, decisions and issues." if agent else ""))
    names = [] if aid else sorted(areas, key=lambda a: -a[2])
    shown, most = len(names), SHORT if agent and not aid else LONG
    while True:
        text = "\n".join([
            *head,
            *(["Areas: " + ", ".join(f"{t} {n}" for _, t, n in names[:shown])
               + (f" and {len(names) - shown} more" if shown < len(names) else "")] if names else []),
            *(s for name, items, total in parts if items for s in
              (name + (f" (+{total - len(items)})" if total > len(items) else ""), *items)), foot])
        if len(text) <= most:
            return text
        if shown > 8:                               # too long: cut area names, then the longest lists. The user's words stay longer
            shown -= 1
            continue
        longest = max(reversed(parts), key=lambda p: len(p[1]) - (.5 if p is parts[0] else 0))
        if not longest[1]:
            return clip(text, most)
        longest[1].pop()
