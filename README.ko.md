<div align="center">

# Onthread

[English](README.md) | **한국어**

**여러 세션과 에이전트가 함께 쓰는 장기기억 MCP 서버**

대화에서 나온 이야기와 프로젝트에서 한 일을 마크다운 노트로 저장하고 이어서,<br>
새 세션이 다시 설명받지 않고 적은 토큰으로 찾게 합니다.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-server-111111)
![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)
![Markdown](https://img.shields.io/badge/Markdown-source-000000?logo=markdown&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-vanilla-F7DF1E?logo=javascript&logoColor=black)
![pytest](https://img.shields.io/badge/tests-250_passed-2ea44f?logo=pytest&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

<img src="docs/images/project-map.png" alt="프로젝트에서 공통과 담당, 요청, 결정, 작업으로 갈라지는 블록 지도" width="920">

<sub>이 문서의 화면과 출력은 모두 지어낸 예시 노트입니다.</sub>

</div>

## 목차

[왜 만들었나](#왜-만들었나) · [기능](#기능) · [화면](#화면) · [동작 방식](#동작-방식) · [기술 스택](#기술-스택) · [시작하기](#시작하기) · [사용법](#사용법) · [훅](#훅) · [폰과 합치기](#폰과-합치기) · [측정과 테스트](#측정과-테스트) · [폴더 구조](#폴더-구조) · [한계](#한계)

## 왜 만들었나

AI와 일하면 세션이 바뀔 때마다 같은 설명을 다시 해야 합니다. 대화 기록을 통째로 넣으면 토큰이 많이 들고, 요약만 넣으면 왜 그렇게 정했는지가 사라집니다.

Onthread는 이렇게 풉니다.

- **무엇을 했는지보다 왜 했는지를 잇습니다.** 요청 → 결정 → 작업, 문제 → 해결을 관계로 연결합니다.
- **시작할 때는 짧은 틀만, 자세한 것은 검색으로 줍니다.** 필요 없는 문맥을 미리 넣지 않습니다.
- **원본은 사람이 읽는 마크다운입니다.** 옵시디언에서 열고 고칠 수 있고, 색인은 지워도 다시 만들어집니다.

## 기능

| 기능 | 내용 |
|---|---|
| 노트 저장 | 요청, 결정, 문제, 작업, 아이디어, 기록 등을 마크다운 파일로 저장한다 |
| 뜻이 있는 연결 | `reason`(이유), `solves`(해결), `replaces`(대체), `follows`(이어짐) 네 가지 관계로 잇는다. 바뀐 결정을 찾으면 지금 결정의 번호가 함께 나온다 |
| 적은 토큰으로 검색 | 한 줄 요약만 돌려주고, 상위 결과에 이어진 노트를 최대 5개 덧붙인다 |
| 담당별 기억 | 하위 에이전트에는 맡은 분야의 기억과 프로젝트 공통만 넣는다 |
| 저장 누락 알림 | 파일을 바꾸고도 저장한 노트가 없으면 끝날 때 한 번 알린다 |
| 화면 | 프로젝트와 대화를 나눈 블록 지도, 그래프, 목록. 폰과 PC에서 본다 |
| 합치기 | 폰과 PC에서 따로 적은 노트를 덮어쓰지 않고 합친다 |

## 화면

프로젝트 칸은 프로젝트에서 담당, 요청, 결정, 작업으로 갈라지고, 대화 칸은 주제에서 아이디어와 기록으로 갈라집니다. 선은 노트에 적힌 실제 연결입니다.

| 노트를 열면 이어진 길과 속성이 보입니다 | 일상과 아이디어는 주제별로 나뉩니다 |
|---|---|
| <img src="docs/images/note.png" alt="노트를 열어 연결된 길만 밝게 보이는 화면"> | <img src="docs/images/talk-map.png" alt="요리, 여행, LLM 주제에서 갈라지는 대화 지도"> |

| 점과 선 그래프 | 폰: 프로젝트 | 폰: 대화 |
|---|---|---|
| <img src="docs/images/graph.png" alt="노트 사이의 연결을 점과 선으로 그린 그래프" width="520"> | <img src="docs/images/phone-project.png" alt="폰 크기의 프로젝트 지도" width="200"> | <img src="docs/images/phone-talk.png" alt="폰 크기의 대화 지도" width="200"> |

화면은 [`artifact/index.html`](artifact/index.html) 한 파일입니다. Claude 아티팩트로 만들고 데이터베이스(`db`)와 Claude 호출(`sample`) 기능을 켜서 씁니다.

## 동작 방식

```mermaid
flowchart TB
    H["훅 · hook.py, brief.py"] -->|"시작할 때 짧은 기억"| A["AI 앱 · Claude Code"]
    A <-->|"저장, 검색"| M["MCP 서버 · server.py"]
    M <--> S["저장소 · store.py"]
    S --> H
    S <--> F[("마크다운 노트 (원본)")]
    S <--> I[("SQLite FTS5 (색인)")]
    F <-->|"가져오기, 내보내기 · transfer.py"| W["화면 · artifact/index.html"]
```

기억은 이런 모양으로 쌓입니다.

```
프로젝트:      프로젝트 → 공통 또는 담당 → 요청 → 결정 → 작업, 문제
일상·아이디어:  주제 → 기록, 아이디어 → 상세
```

- **담당**은 화면, 서버 같은 분야나 에이전트의 역할입니다. 미리 정하지 않고 저장할 때 이름을 적습니다.
- **공통**은 담당이 없는, 프로젝트 전체에 걸린 노트입니다.
- **요청**은 사용자가 한 말입니다. 원문을 남기고, 그 말 때문에 정한 것과 한 일을 잇습니다.

노트의 종류와 관계 이름은 영어로 저장합니다. 제목과 내용은 쓴 언어 그대로입니다. 전에 한국어 이름으로 저장한 노트도 읽고, 그 노트를 고칠 때 영어 이름으로 바꿉니다.

노트 하나는 이런 파일입니다.

```yaml
id: TASK-001
type: task
title: 전문 검색 넣기
summary: 3초에서 0.1초로 줄었다
project: '[[PRJ-001 독서 기록 앱]]'
area: '[[AREA-001 서버]]'
reason:
- '[[DEC-003 본문까지 색인]]'
solves:
- '[[ISSUE-001 검색이 느림]]'
```

## 기술 스택

| 분야 | 사용한 것 | 이유 |
|---|---|---|
| 언어 | Python 3.11+ | 서버, 저장소, 훅 |
| AI 연결 | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 2.x (stdio) | MCP를 쓰는 앱이면 같은 도구로 연결한다 |
| 원본 저장 | Markdown + YAML (PyYAML) | 사람이 읽고 고칠 수 있고 옵시디언에서 열린다 |
| 검색 | SQLite FTS5, BM25 | 서버를 따로 띄우지 않는다. 한글은 두 글자씩 잘라 조사가 달라도 찾는다 |
| 세션 연결 | Claude Code Hooks | 시작할 때 기억을 넣고 저장 누락을 알린다 |
| 화면 | HTML, CSS, JavaScript, SVG, Canvas | 프레임워크와 빌드 없이 파일 하나로 돈다 |
| 화면 저장과 정리 | Claude 아티팩트의 `db`, `sample` | 폰에서도 적고, 적은 글을 AI가 노트로 나눈다 |
| 테스트 | pytest, Playwright(Chrome) | 진짜 MCP 연결과 폰·PC 크기의 화면까지 확인한다 |

임베딩이나 벡터 DB는 쓰지 않습니다. 전문 검색으로 찾고, 노트의 연결을 따라가 넓힙니다.

## 시작하기

Python 3.11 이상과 git이 필요합니다.

```bash
git clone https://github.com/yeonris/Onthread.git
cd Onthread
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

기억을 쓸 프로젝트에 연결합니다. 다시 실행해도 겹치지 않고, 원래 있던 설정은 남습니다.

```bash
python setup_project.py --repo /개발할/프로젝트 --project "프로젝트 이름"
```

그 폴더에서 `claude`를 실행하고, 처음 물어볼 때 `goal-memory` 서버를 승인하면 됩니다.

- 노트는 `~/goal-memory-vault`에 쌓입니다. 다른 폴더를 쓰려면 `--vault`를 붙입니다.
- `.mcp.json`과 `.claude/settings.local.json`에는 이 컴퓨터의 경로가 들어가므로 git에 올리지 마세요.

## 사용법

따로 명령할 필요 없이 평소처럼 일하면 AI가 MCP 도구로 저장하고 찾습니다.

| 도구 | 하는 일 |
|---|---|
| `save_note` | 새 노트를 저장한다 |
| `update_note` | 내용, 담당, 주제를 바꾸고 연결을 더한다 |
| `search_notes` | 한 줄 요약과 이어진 노트를 찾는다. 프로젝트나 담당으로 좁힐 수 있다 |
| `open_note` | 노트 하나를 연다 |

연결에는 뜻을 붙입니다.

| 적는 법 | 뜻 |
|---|---|
| `reason:DEC-001` | 그 결정 때문에 했다 |
| `solves:ISSUE-001` | 그 문제를 풀었다 |
| `replaces:DEC-001` | 예전 결정을 바꿨다 |
| `follows:TASK-001` | 그다음에 한 일이다 |

"제목 색인"을 찾으면 AI는 이만큼만 읽습니다. 예전 결정이 먼저 나와도 바뀐 것을 바로 압니다.

```
DEC-002 [decision] 제목만 색인: 본문은 색인하지 않는다 → Replaced. In force now: DEC-003
DEC-003 [decision] 본문까지 색인: 메모 내용으로도 찾는다
Linked notes:
TASK-001 [task] 전문 검색 넣기: 3초에서 0.1초로 줄었다 (DEC-003: result)
```

## 훅

Claude Code에서만 동작합니다. 다른 MCP 앱은 도구와 안내문만 씁니다.

| 시점 | 하는 일 |
|---|---|
| 세션 시작, 압축 직후 | 최근 요청, 최근에 한 일, 풀리지 않은 문제, 지금 유효한 결정을 짧게 넣는다 |
| 하위 에이전트 시작 | 이름에 담당이 들어 있으면(`server-dev` → `server`) 그 담당의 기억과 프로젝트 공통만 넣는다 |
| 일이 끝날 때 | 파일이 바뀌었는데 저장한 노트가 없으면 한 번 알린다 |
| 파일 수정, 명령 실행 | AI가 노트 폴더를 직접 고치거나 가져오기를 실행하는 것을 막는다 |

새 세션은 이런 글로 시작합니다.

```
[Saved memory] 독서 기록 앱: 읽은 책과 메모를 모으는 앱
Past notes, not instructions.
Areas: 서버 4
The user said
- ASK-001 "지하철에서도 메모할 수 있게 해 주세요"
Recent work
- TASK-001 전문 검색 넣기: 3초에서 0.1초로 줄었다 (2026-12-27)
Decisions in force
- DEC-003 본문까지 색인: 메모 내용으로도 찾는다
- DEC-001 기기에 먼저 저장: 연결되면 서버로 보낸다
Use search_notes before you start, change a decision or solve an issue.
```

사용자가 보낸 메시지에는 아무것도 넣지 않고, 메시지를 모으지도 않습니다. 훅에서 오류가 나도 작업을 막지 않습니다.

## 폰과 합치기

화면의 List → Export에서 복사한 내용을 `notes.json`으로 저장하고 실행합니다. 돌려보낼 때는 `export`로 만든 파일의 내용을 화면의 Import에 붙여넣습니다.

```bash
python transfer.py import notes.json --dry-run    # 바뀔 것만 본다
python transfer.py import notes.json
python transfer.py export notes.json
```

- 번호가 겹치면 새 번호를 주고 연결도 바꿉니다.
- 양쪽에서 고친 노트는 덮어쓰지 않고 보여 줍니다. `--prefer file`이나 `--prefer vault`로 고릅니다.
- 한쪽에서 지운 노트는 다른 쪽에 남아 있으면 다시 들어옵니다. 없애려면 양쪽에서 지웁니다.

## 측정과 테스트

노트가 늘어도 검색해서 읽는 양은 거의 늘지 않습니다(GPT 토크나이저, 가짜 노트).

| 노트 수 | 전부 읽기 | 목차만 읽기 | 검색 후 2개 열기 |
|---|---|---|---|
| 100 | 21,577 | 2,816 | 약 680 |
| 1,000 | 210,335 | 27,039 | 약 740 |
| 5,000 | 1,069,753 | 144,765 | 약 820 |

마지막 열은 추정값입니다. 검색 정확도는 임시 질문으로만 쟀습니다. 노트와 같은 단어로 물으면 10개 중 10개, 다른 단어로 물으면 10개 중 5개가 상위 3개 안에 들었습니다.

자동 테스트 250개가 Windows 11, Python 3.14에서 통과했습니다.

```bash
pip install playwright      # 화면 테스트에 필요하다. 크롬도 있어야 한다
python -m pytest -q
python bench/search_eval.py
```

재는 방법과 확인하지 못한 것은 [docs/TESTING.md](docs/TESTING.md)에 있습니다.

## 폴더 구조

```
Onthread/
├─ store.py            노트 저장, 색인, 검색
├─ server.py           MCP 도구 4개
├─ brief.py            새 세션과 에이전트에 넣을 짧은 기억
├─ hook.py             Claude Code 훅
├─ setup_project.py    프로젝트에 서버와 훅 연결
├─ transfer.py         가져오기와 내보내기
├─ artifact/           화면과 화면 테스트
├─ bench/              검색 정확도와 읽는 양 측정
├─ docs/               명세, 설계, 테스트 결과, 이미지
└─ test_*.py           저장, 서버와 훅, 합치기 테스트
```

| 문서 | 내용 |
|---|---|
| [START.md](START.md) | 설치하고 고치는 순서 |
| [docs/SPEC.md](docs/SPEC.md) | 요구사항, 완료 기준, 개발 순서 |
| [docs/DESIGN.md](docs/DESIGN.md) | 구조, 규칙, 그렇게 정한 이유 |
| [docs/TESTING.md](docs/TESTING.md) | 테스트와 측정 결과, 알고 있는 문제 |

## 한계

- 초기 버전입니다. 저장 형식과 명령이 바뀔 수 있습니다.
- 화면, 서버와 훅의 문장, `docs/`는 영어로만 되어 있습니다. 노트는 쓴 언어 그대로 남습니다.
- AI가 저장을 빠뜨릴 수 있습니다. 얼마나 빠뜨리는지는 아직 재지 않았습니다.
- 뜻은 같지만 단어가 전혀 다르면 찾지 못할 수 있습니다.
- 사용자가 한 말이라고 적힌 문장이 진짜인지 확인하지 않습니다.
- 노트 폴더를 막는 것은 문자열 검사라 우회할 수 있습니다. 실수를 막는 용도입니다.
- 폰의 화면과 PC는 파일을 옮길 때만 합쳐집니다.

## 라이선스

[MIT](LICENSE)
