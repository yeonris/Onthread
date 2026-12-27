"""Claude 등 MCP 클라이언트에 연결하는 서버. 실행: python server.py"""
import os

from mcp.server.mcpserver import MCPServer

from store import BODY_MAX, KOREAN, STRAY, Store, StoreError

PROJECT = os.environ.get("GOAL_PROJECT", "")
store = Store(os.environ.get("GOAL_MEMORY_DIR", "~/goal-memory-vault"))
mcp = MCPServer("goal-memory", instructions=(
    "여러 세션과 에이전트가 함께 쓰는 장기기억이다. 남길 만한 것이 나오면 따로 부탁하지 않아도 save_note로 저장한다. "
    "일상이나 업무에서 있었던 일, 알게 된 것, 사람이나 약속 이야기는 record, 해 보고 싶은 생각은 idea다. "
    "record와 idea에는 topics로 주제를 붙인다. 주제는 하나만 붙이고, 정말 두 분야에 걸칠 때만 둘을 붙인다. "
    "프로젝트에서는 마친 일(task: 한 일, 이유, 결과), 정한 것(decision), 막힌 것(issue)을 area에 담당을 적어 저장한다. "
    "담당은 화면, 서버 같은 분야나 맡은 역할이다. 있는 담당을 먼저 쓴다. 프로젝트 전체에 걸린 것은 area를 비워 공통으로 둔다. "
    "사용자가 프로젝트에 대해 해 달라고 하거나, 불만을 말하거나, 방향을 바꾸면 request로 저장한다. quote에 한 말을 그대로, summary에 뜻을 한 줄로 적는다. "
    "'계속해' 같은 말과 비밀번호나 키가 든 말은 저장하지 않는다. 그 말 때문에 정한 것과 한 일은 reason으로 잇는다. "
    "일상처럼 이 프로젝트와 관계없는 이야기는 project를 Unsorted로 적는다. "
    "links에는 관계를 붙일 수 있다. reason:ID(그것 때문에 했다), solves:ID(그 문제를 풀었다), replaces:ID(예전 결정을 바꿨다), follows:ID(그다음에 한 일). "
    "정한 것이 바뀌면 예전 노트를 고치지 말고 새 결정을 replaces로 잇는다. "
    "담당 일을 시작하기 전, 이미 정한 것을 바꾸기 전, 막힌 문제를 풀기 전에 search_notes로 찾는다. "
    "목록과 연결된 노트를 보고 필요한 노트만 open_note로 연다. '바뀜'이라고 나온 노트는 믿지 말고 지금 노트를 본다. "
    "지금 할 일과 진행 상태는 여기 적지 않는다. DevGraph가 맡는다."))


def guard(fn):
    try:
        return fn()
    except StoreError as e:
        return f"거부됨: {e}"


def few(topics):
    """AI가 주제를 잘게 나누면 지도가 복잡해진다. 사람이 파일이나 화면에서 적는 것은 막지 않는다."""
    if len(topics or []) > 2:
        raise StoreError("주제는 하나만 붙이세요. 정말 두 분야에 걸칠 때만 둘까지 됩니다.")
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


def told(what, field, mine, before):
    """빠뜨린 이름이나 비슷한 이름이 늘어나는 것을 AI가 바로 고칠 수 있게 알린다."""
    known = f" 있는 {what}: {', '.join(before[:50])}" if before else ""
    is_, object_ = ("이", "을") if what == "담당" else ("가", "를")
    if not mine and what == "담당":
        return f"\n담당이 없습니다(프로젝트 공통). 프로젝트 전체에 걸린 것이면 그대로 두고, 한 분야의 일이면 update_note의 area로 붙이세요.{known}"
    if not mine:
        return f"\n{what}{is_} 없습니다. update_note의 {field}로 붙이세요.{known}"
    new = [t for t in mine if t not in before]
    if not new or not before:
        return f"\n{what}: {', '.join(mine)}"
    return (f"\n{what}: {', '.join(mine)}\n새 {what}{object_} 만들었습니다: {', '.join(new)}. "
            f"뜻이 같은 {what}{is_} 있으면 update_note로 바꾸세요.{known}")


@mcp.tool()
def save_note(type: str, title: str, summary: str, body: str, project: str = "", area: str = "",
              links: list[str] | None = None, topics: list[str] | None = None, quote: str = "") -> str:
    """새 노트 저장. type: request(사용자가 한 말)/record(있었던 일, 알게 된 것)/idea(생각)/mechanism(동작 방식)/decision(정한 것)/issue(막힌 것)/task(마친 일)/log(진행)/project. task는 한 일, 이유, 결과를 적는다.
    summary는 120자 이하 한 줄. area는 프로젝트 안의 담당(화면, 서버 같은 분야나 맡은 역할) 하나.
    links는 관련 노트 ID. 뜻이 있으면 'reason:DEC-001', 'solves:ISSUE-001', 'replaces:DEC-001', 'follows:TASK-001'처럼 적는다.
    topics는 게임, LLM처럼 다른 대화와도 묶일 넓은 주제 이름 하나. 정말 두 분야에 걸칠 때만 둘. record와 idea에는 꼭 붙인다.
    quote는 사용자가 한 말을 오타까지 그대로 적는다. request에는 꼭 필요하다."""
    def run():
        kind = KOREAN.get(type, type)
        if kind in ("topic", "area"):
            raise StoreError("주제와 담당은 따로 만들지 않습니다. 노트를 저장할 때 topics나 area에 이름을 적으세요.")
        where = project or PROJECT
        before, known, (plain, rels) = [t for _, t in store.topics()], areas(where), split(links)
        nid = store.save(kind, title, summary, body, where, plain, few(topics) or [], area, rels, quote)
        mine, his = store.topics_of(nid), store.area_of(nid)
        out = f"저장됨: {nid}"
        if his or where not in ("", STRAY) and kind in ("request", "task", "decision", "issue", "mechanism", "log"):
            out += told("담당", "area", [his] if his else [], known)
        if mine or not his and kind in ("record", "idea"):
            out += told("주제", "topics", mine, before)
        return out
    return guard(run)


@mcp.tool()
def update_note(id: str, summary: str, body: str, area: str | None = None, links: list[str] | None = None,
                topics: list[str] | None = None) -> str:
    """노트 내용 교체. area와 topics를 주면 그것으로 바꾸고, 빼면 그대로 둔다. links는 있던 연결에 더한다.
    정한 것이 바뀌었으면 고치지 말고 save_note로 새 결정을 'replaces:ID'로 잇는다."""
    def run():
        before, (plain, rels) = [t for _, t in store.topics()], split(links)
        known = areas(store._row(id)["project"])
        store.update(id, summary, body, few(topics), area, plain, rels)
        return f"수정됨: {id}" + (told("담당", "area", [store.area_of(id)], known) if area else "") + (
            told("주제", "topics", store.topics_of(id), before) if topics else "")
    return guard(run)


@mcp.tool()
def search_notes(query: str, project: str = "", area: str = "") -> str:
    """노트를 찾아 ID와 한 줄 요약만 돌려준다. 맨 위 노트들에 연결된 노트의 요약과 관계도 함께 준다.
    area를 주면 그 담당의 노트만 찾는다."""
    def run():
        where = project or (PROJECT if area else "")
        line = lambda i, k, t, m: f"{i} [{k}] {t}: {m}" + (f" → 바뀜. 지금은 {new}" if (new := store.newest(i)) else "")
        found = store.search(query, where, area=area)
        if not found:
            return "결과 없음. 다른 단어로 찾아보세요."
        near = [f"{line(*r)} ({src}{': ' + how if (how := store.relation(src, r[0])) else '에 연결'})"
                for *r, src in store.nearby(found, where)]
        return "\n".join([*(line(*r) for r in found), *(["연결된 노트:", *near] if near else [])])
    return guard(run)


@mcp.tool()
def open_note(id: str) -> str:
    """노트 하나의 본문과, 연결된 노트의 관계와 제목."""
    def run():
        row, body, near = store.open(id)
        if len(body) > BODY_MAX:
            body = body[:BODY_MAX] + f"\n(전체 {len(body)}자 중 {BODY_MAX}자만 표시)"
        area, quote, new = store.area_of(id), str(store.meta(id).get("quote") or ""), store.newest(id)
        near = [n for n in near if n[0] != row["area"]]
        plain = ", ".join(f"{i} {t}" for i, _, t, how in near if not how)
        return "\n".join([
            f"{row['id']} [{row['type']}] {row['title']}",
            *([f"이 내용은 바뀌었습니다. 지금은 {new} {store._row(new)['title']}"] if new else []),
            *([f"담당: {area}"] if area else []),
            *([f"사용자가 한 말: {quote}"] if quote else []), body, "",
            *(f"{how}: {i} {t}" for i, _, t, how in near if how),
            *([f"연결: {plain or '없음'}"] if plain or not near else [])])
    return guard(run)


if __name__ == "__main__":
    mcp.run()
