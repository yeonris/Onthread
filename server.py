"""Claude 등 MCP 클라이언트에 연결하는 서버. 실행: python server.py"""
import os

from mcp.server.mcpserver import MCPServer

from store import BODY_MAX, KOREAN, STRAY, Store, StoreError

PROJECT = os.environ.get("GOAL_PROJECT", "")
store = Store(os.environ.get("GOAL_MEMORY_DIR", "~/goal-memory-vault"))
mcp = MCPServer("goal-memory", instructions=(
    "This is a long-term memory shared by many sessions and agents. When something worth keeping comes up, save it with save_note without being asked. "
    "Write notes in the language the user writes in, and keep the type and relation names in English. "
    "Things that happened in daily life or at work, things learned, and things about people or appointments are a record. A thought the user wants to try is an idea. "
    "Give every record and idea a topic in topics. Give only one topic, or two only when it truly belongs to two fields. "
    "In a project, save finished work (task: what was done, why, the result), what was decided (decision) and what is stuck (issue), with an area. "
    "An area is a field such as UI or server, or a role. Use an existing area first. Leave area empty for things that apply to the whole project, so they are shared. "
    "When the user asks for something in a project, complains, or changes direction, save a request: copy the words exactly into quote and put their meaning in summary, in one line. "
    "Do not save words like 'continue', or words that contain a password or key. Link the decisions and work that came from a request with reason. "
    "For everyday talk that has nothing to do with this project, set project to Unsorted. "
    "links can carry a relation: reason:ID (done because of it), solves:ID (fixed that issue), replaces:ID (changed an earlier decision), follows:ID (work that came after it). "
    "When a decision changes, do not edit the old note. Save a new decision and link it with replaces. "
    "Search with search_notes before starting work in an area, before changing something already decided, and before solving a stuck problem. "
    "Look at the list and the linked notes, and open only the notes you need with open_note. Do not trust a note marked 'Replaced'. Read the one in force. "
    "Do not write current to-dos or progress here. DevGraph handles those."))


def guard(fn):
    try:
        return fn()
    except StoreError as e:
        return f"Refused: {e}"


def few(topics):
    """AI가 주제를 잘게 나누면 지도가 복잡해진다. 사람이 파일이나 화면에서 적는 것은 막지 않는다."""
    if len(topics or []) > 2:
        raise StoreError("give only one topic. Two are allowed only when the note truly belongs to two fields.")
    return topics


def split(links):
    """'solves:ISSUE-001'과 'DEC-002'를 (뜻 없는 연결, {ID: 관계})로 나눈다."""
    pairs = [[x.strip() for x in str(i).replace("：", ":").rpartition(":")[::2]] for i in links or []]
    return [i for kind, i in pairs if not kind], {i: kind for kind, i in pairs if kind}


def areas(project):
    """쓰이고 있는 담당 이름."""
    try:
        return [t for _, t, n in store.areas(project) if n] if project else []
    except StoreError:                          # 아직 없는 프로젝트
        return []


def told(what, mine, before):
    """빠뜨린 이름이나 비슷한 이름이 늘어나는 것을 AI가 바로 고칠 수 있게 알린다."""
    known = f" Existing {what}s: {', '.join(before[:50])}" if before else ""
    if not mine and what == "area":
        return ("\nNo area (shared by the whole project). Leave it if it applies to the whole project. "
                f"If it belongs to one field, add one with area in update_note.{known}")
    if not mine:
        return f"\nNo {what}. Add one with {what}s in update_note.{known}"
    out, new = f"\n{what.capitalize()}: {', '.join(mine)}", [t for t in mine if t not in before]
    if not new or not before:
        return out
    return f"{out}\nNew {what}: {', '.join(new)}. If an existing {what} means the same, change it with update_note.{known}"


@mcp.tool()
def save_note(type: str, title: str, summary: str, body: str, project: str = "", area: str = "",
              links: list[str] | None = None, topics: list[str] | None = None, quote: str = "") -> str:
    """Save a new note. type: request (what the user asked for)/record (what happened or was learned)/idea (a thought)/mechanism (how it works)/decision (what was decided)/issue (what is stuck)/task (finished work)/log (progress)/project. For a task, write what was done, why, and the result.
    Write in the user's language. summary is one line of up to 120 characters. area is one field or role within the project, such as UI or server.
    links are IDs of related notes. If a link has a meaning, write it like 'reason:DEC-001', 'solves:ISSUE-001', 'replaces:DEC-001', 'follows:TASK-001'.
    topics is one broad topic name that other conversations can share, such as games or LLM. Two only when it truly belongs to two fields. Required for a record or idea.
    quote is what the user said, copied exactly, typos included. Required for a request."""
    def run():
        kind = KOREAN.get(type, type)
        if kind in ("topic", "area"):
            raise StoreError("topics and areas are not saved on their own. Write the name in topics or area when you save a note.")
        where = project or PROJECT
        before, known, (plain, rels) = [t for _, t in store.topics()], areas(where), split(links)
        nid = store.save(kind, title, summary, body, where, plain, few(topics) or [], area, rels, quote)
        mine, his = store.topics_of(nid), store.area_of(nid)
        out = f"Saved: {nid}"
        if his or where not in ("", STRAY) and kind in ("request", "task", "decision", "issue", "mechanism", "log"):
            out += told("area", [his] if his else [], known)
        if mine or not his and kind in ("record", "idea"):
            out += told("topic", mine, before)
        return out
    return guard(run)


@mcp.tool()
def update_note(id: str, summary: str, body: str, area: str | None = None, links: list[str] | None = None,
                topics: list[str] | None = None) -> str:
    """Replace the content of a note. area and topics are replaced if given and kept if left out. links are added to the existing ones.
    If a decision has changed, do not edit it. Save a new decision with save_note and link it with 'replaces:ID'."""
    def run():
        before, (plain, rels) = [t for _, t in store.topics()], split(links)
        known = areas(store._row(id)["project"])
        store.update(id, summary, body, few(topics), area, plain, rels)
        return f"Updated: {id}" + (told("area", [store.area_of(id)], known) if area else "") + (
            told("topic", store.topics_of(id), before) if topics else "")
    return guard(run)


@mcp.tool()
def search_notes(query: str, project: str = "", area: str = "") -> str:
    """Find notes and return only their IDs and one-line summaries, plus summaries of the notes linked to the top results and how they are related.
    If area is given, search only the notes of that area."""
    def run():
        where = project or (PROJECT if area else "")
        line = lambda i, k, t, m: f"{i} [{k}] {t}: {m}" + (f" → Replaced. In force now: {new}" if (new := store.newest(i)) else "")
        found = store.search(query, where, area=area)
        if not found:
            return "No results. Try other words."
        near = [f"{line(*r)} ({src}{': ' + how if (how := store.relation(src, r[0])) else ': linked'})"
                for *r, src in store.nearby(found, where)]
        return "\n".join([*(line(*r) for r in found), *(["Linked notes:", *near] if near else [])])
    return guard(run)


@mcp.tool()
def open_note(id: str) -> str:
    """Open one note: its body, and the relations and titles of its linked notes."""
    def run():
        row, body, near = store.open(id)
        if len(body) > BODY_MAX:
            body = body[:BODY_MAX] + f"\n(showing {BODY_MAX} of {len(body)} characters)"
        area, quote, new = store.area_of(id), str(store.meta(id).get("quote") or ""), store.newest(id)
        near = [n for n in near if n[0] != row["area"]]
        plain = ", ".join(f"{i} {t}" for i, _, t, how in near if not how)
        return "\n".join([
            f"{row['id']} [{row['type']}] {row['title']}",
            *([f"This was replaced. In force now: {new} {store._row(new)['title']}"] if new else []),
            *([f"Area: {area}"] if area else []),
            *([f"What the user said: {quote}"] if quote else []), body, "",
            *(f"{how}: {i} {t}" for i, _, t, how in near if how),
            *([f"Links: {plain or 'none'}"] if plain or not near else [])])
    return guard(run)


if __name__ == "__main__":
    mcp.run()
