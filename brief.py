"""새 세션과 하위 에이전트에게 넣어 줄 짧은 기억. 자세한 것은 search_notes로 찾게 한다."""
import datetime

from store import StoreError, one_line, topic_key

LONG, SHORT = 900, 500             # 전체 틀과 담당별 기억, 역할을 알 수 없는 에이전트에게 줄 글자 수. 900자가 500토큰쯤이다
LINE, SHORT_LINE = 90, 50          # 노트 한 줄의 길이


def clip(text, size):
    return text if len(text) <= size else text[:size - 1] + "…"


def day(created):
    """노트의 시각을 이 컴퓨터의 날짜로."""
    try:
        return datetime.datetime.fromisoformat(str(created)).astimezone().date().isoformat()
    except ValueError:
        return ""


def area_for(name, areas):
    """에이전트 이름에 들어 있는 담당. '서버-개발자'는 서버다. 없으면 빈칸."""
    fits = [(len(topic_key(t)), i, t) for i, t, _ in areas if len(topic_key(t)) > 1 and topic_key(t) in topic_key(name)]
    return max(fits)[1:] if fits else ("", "")


def rows(store, kind, pid, areas=None, gone=""):
    """유효한 노트. areas는 담당 ID들이고 빈칸은 공통, None이면 모두다. gone이 'replaces'면 바뀐 노트를, 'solves'면 풀린 문제를 뺀다. 많이 이어진 것, 새것 순서다."""
    return store.db.execute(
        "select n.id,n.title,n.summary from notes n where n.type=? and n.project=? "
        + (f"and n.area in ({','.join('?' * len(areas))}) " if areas is not None else "") + "and not exists (select 1 from links l join notes o on o.id=l.src where l.dst=n.id and l.kind=?) "
        "order by " + ("(select count(*) from links l where l.dst=n.id) desc, " if gone == "replaces" else "")
        + "cast(substr(n.id, instr(n.id,'-')+1) as integer) desc", (kind, pid, *(areas or ()), gone or "-")).fetchall()


def line(i, title, summary, size=LINE):
    return clip(f"- {i} {title}" + (f": {summary}" if summary != title else ""), size)


def brief(store, project, agent=""):
    """전체 틀. agent가 있으면 그 담당의 기억과 프로젝트 공통만. 이 프로젝트의 기록이 없으면 빈칸."""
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
        if shown > 8:                               # 길면 담당 이름, 그다음 많은 목록부터 줄인다. 사용자의 말은 더 오래 남긴다
            shown -= 1
            continue
        longest = max(reversed(parts), key=lambda p: len(p[1]) - (.5 if p is parts[0] else 0))
        if not longest[1]:
            return clip(text, most)
        longest[1].pop()
