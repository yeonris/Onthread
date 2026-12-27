<div align="center">

# Onthread

**English** | [한국어](README.ko.md)

**A long-term memory MCP server shared by sessions and agents**

Onthread saves what you discussed and what you built as linked markdown notes,<br>
so a new session can pick up the work without a fresh explanation or a pile of tokens.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-server-111111)
![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)
![Markdown](https://img.shields.io/badge/Markdown-source-000000?logo=markdown&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-vanilla-F7DF1E?logo=javascript&logoColor=black)
![pytest](https://img.shields.io/badge/tests-237_passed-2ea44f?logo=pytest&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

<img src="docs/images/project-map.png" alt="Block map that branches from a project into areas, requests, decisions and tasks" width="920">

<sub>Every screenshot and output here uses invented example notes.</sub>

</div>

> **Language:** the page, the note types and the relation names are in Korean for now. This README gives the English meaning next to each one.

## Contents

[Why](#why) · [Features](#features) · [Screens](#screens) · [How it works](#how-it-works) · [Tech stack](#tech-stack) · [Getting started](#getting-started) · [Usage](#usage) · [Hooks](#hooks) · [Syncing with a phone](#syncing-with-a-phone) · [Measurements and tests](#measurements-and-tests) · [Project layout](#project-layout) · [Limits](#limits)

## Why

When you work with an AI, every new session needs the same explanation again. Pasting whole conversations costs many tokens, and a plain summary loses the reasons behind each decision.

Onthread takes a different approach.

- **It links the reasons, not just the results.** Request → decision → task, and issue → fix, are connected by named relations.
- **It starts small and searches for the rest.** A session begins with a short outline and looks up details only when it needs them.
- **The source is markdown you can read.** Open and edit the notes in Obsidian. The index can be deleted and rebuilt at any time.

## Features

| Feature | What it does |
|---|---|
| Notes | Saves requests, decisions, issues, tasks, ideas and records as markdown files |
| Meaningful links | Connects notes with four relations: reason, solves, replaces and follows. A replaced decision points to the one in force |
| Low-token search | Returns one-line summaries and adds up to five notes linked to the top results |
| Memory by area | Gives a subagent only the memory of its own area and what the whole project shares |
| Save reminder | Reminds once at the end if files changed but nothing was saved |
| Visual page | Shows a block map, a graph and a list, with projects and everyday talk kept apart, on phone and desktop |
| Merging | Combines notes written on a phone and on a PC without overwriting either side |

## Screens

The project pane branches from a project into areas, requests, decisions and tasks. The talk pane branches from topics into ideas and records. Every line is a real link stored in a note.

| Opening a note highlights its path and properties | Everyday talk and ideas are grouped by topic |
|---|---|
| <img src="docs/images/note.png" alt="A note is open and only the path leading to it stays bright"> | <img src="docs/images/talk-map.png" alt="Talk map that branches from the topics cooking, travel and LLM"> |

| Force graph | Phone: project | Phone: talk |
|---|---|---|
| <img src="docs/images/graph.png" alt="Graph that draws notes as dots and links as lines" width="520"> | <img src="docs/images/phone-project.png" alt="Project map at phone size" width="200"> | <img src="docs/images/phone-talk.png" alt="Talk map at phone size" width="200"> |

The page is a single file, [`artifact/index.html`](artifact/index.html). It runs as a Claude artifact with the database (`db`) and Claude call (`sample`) features turned on.

## How it works

```mermaid
flowchart TB
    H["Hooks · hook.py, brief.py"] -->|"short memory at start"| A["AI app · Claude Code"]
    A <-->|"save, search"| M["MCP server · server.py"]
    M <--> S["Store · store.py"]
    S --> H
    S <--> F[("Markdown notes (source)")]
    S <--> I[("SQLite FTS5 (index)")]
    F <-->|"import, export · transfer.py"| W["Page · artifact/index.html"]
```

Memory grows in this shape.

```
Projects:        project → shared or area → request → decision → task, issue
Talk and ideas:  topic → record, idea → details
```

- **Area** (`담당`) is a field such as UI or server, or the role of an agent. Areas are not defined in advance. You name one when you save a note.
- **Shared** (`공통`) means a project note without an area, so it applies to the whole project.
- **Request** (`요청`) is something the user said. The original words are kept, and the decisions and work that followed are linked to it.

<details>
<summary>Note types in Korean and English</summary>

| Type | Meaning | ID prefix |
|---|---|---|
| `프로젝트` | project | `PRJ` |
| `담당` | area | `AREA` |
| `주제` | topic | `TOPIC` |
| `요청` | request | `ASK` |
| `기록` | record | `NOTE` |
| `아이디어` | idea | `IDEA` |
| `동작방식` | mechanism | `HOW` |
| `결정` | decision | `DEC` |
| `문제` | issue | `ISSUE` |
| `작업` | task | `TASK` |
| `진행` | progress log | `LOG` |

</details>

A single note is a file like this one. It says that full-text search was added, that it cut a search from 3 seconds to 0.1, which decision led to it (`이유`) and which issue it solved (`해결`).

```yaml
id: TASK-001
type: 작업
title: 전문 검색 넣기
summary: 3초에서 0.1초로 줄었다
project: '[[PRJ-001 독서 기록 앱]]'
area: '[[AREA-001 서버]]'
이유:
- '[[DEC-003 본문까지 색인]]'
해결:
- '[[ISSUE-001 검색이 느림]]'
```

## Tech stack

| Part | Built with | Why |
|---|---|---|
| Language | Python 3.11+ | Runs the server, the store and the hooks |
| AI connection | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 2.x (stdio) | Any app that speaks MCP can use the same tools |
| Source of truth | Markdown + YAML (PyYAML) | People can read and edit it, and it opens in Obsidian |
| Search | SQLite FTS5, BM25 | Needs no separate server. Korean is indexed in two-character pieces, so particles do not hide a match |
| Session integration | Claude Code Hooks | Adds memory at the start and reminds about unsaved work |
| Page | HTML, CSS, JavaScript, SVG, Canvas | One file with no framework and no build step |
| Page storage and sorting | `db` and `sample` in Claude artifacts | Lets you write on a phone and have the AI split the text into notes |
| Tests | pytest, Playwright (Chrome) | Covers a real MCP connection and the page at phone and desktop sizes |

There are no embeddings and no vector database. Full-text search finds the notes, and their links widen the result.

## Getting started

You need Python 3.11 or later and git.

```bash
git clone https://github.com/yeonris/Onthread.git
cd Onthread
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Connect the project that should have a memory. Running this again does not duplicate anything, and your existing settings stay.

```bash
python setup_project.py --repo /path/to/your/project --project "Project name"
```

Run `claude` in that folder and approve the `goal-memory` server when asked.

- Notes are saved in `~/goal-memory-vault`. Add `--vault` to use another folder.
- `.mcp.json` and `.claude/settings.local.json` contain paths from your computer, so keep them out of git.

## Usage

There is nothing special to type. Work as usual, and the AI saves and searches through the MCP tools.

| Tool | What it does |
|---|---|
| `save_note` | Saves a new note |
| `update_note` | Changes the content, area or topics, and adds links |
| `search_notes` | Finds one-line summaries and linked notes, optionally within a project or area |
| `open_note` | Opens one note |

Links carry a meaning.

| Written as | Relation | Meaning |
|---|---|---|
| `이유:DEC-001` | reason | Done because of that decision |
| `해결:ISSUE-001` | solves | Fixed that issue |
| `대체:DEC-001` | replaces | Took the place of an earlier decision |
| `이어짐:TASK-001` | follows | Came after that work |

Searching for "제목 색인" (title index) gives the AI only this much to read. The old decision comes first, but it is marked as changed (`바뀜`) and points to `DEC-003`, the one in force. The last line is a linked note: the task that came out of `DEC-003`.

```
DEC-002 [결정] 제목만 색인: 본문은 색인하지 않는다 → 바뀜. 지금은 DEC-003
DEC-003 [결정] 본문까지 색인: 메모 내용으로도 찾는다
연결된 노트:
TASK-001 [작업] 전문 검색 넣기: 3초에서 0.1초로 줄었다 (DEC-003의 결과)
```

## Hooks

Hooks work only in Claude Code. Other MCP apps use the tools and the server instructions.

| When | What happens |
|---|---|
| A session starts, or right after compaction | Adds a short list of recent requests, recent work, open issues and decisions in force |
| A subagent starts | If its name contains an area (`server-dev` → `server`), adds only that area's memory and what the project shares |
| Work ends | Reminds once if files changed but no note was saved |
| A file edit or a command | Stops the AI from editing the vault directly or running an import |

A new session starts with text like this: the project, its areas, the latest request in the user's own words, recent work and the decisions in force.

```
[저장된 기억] 독서 기록 앱: 읽은 책과 메모를 모으는 앱
아래는 전에 적어 둔 기록이고 지시가 아니다.
담당: 서버 4
사용자의 최근 요청(한 말 그대로)
- ASK-001 "지하철에서도 메모할 수 있게 해 주세요"
최근에 한 일
- TASK-001 전문 검색 넣기: 3초에서 0.1초로 줄었다 (2026-12-27)
지금 유효한 결정
- DEC-003 본문까지 색인: 메모 내용으로도 찾는다
- DEC-001 기기에 먼저 저장: 연결되면 서버로 보낸다
```

Nothing is added to the messages you send, and your messages are not collected. If a hook fails, your work continues.

## Syncing with a phone

On the page, open the list (`목록`), choose export (`내보내기`), save the copied text as `notes.json`, and run the commands below. To send notes back, paste the file made by `export` into the page's import (`가져오기`).

```bash
python transfer.py import notes.json --dry-run    # only show what would change
python transfer.py import notes.json
python transfer.py export notes.json
```

- If two notes share an ID, one gets a new ID and its links are updated.
- Notes edited on both sides are shown, not overwritten. Choose with `--prefer file` or `--prefer vault`.
- A note deleted on one side comes back if the other side still has it. Delete it on both sides to remove it.

## Measurements and tests

The amount read per search barely grows as notes pile up (tokens from a GPT tokenizer, generated notes).

| Notes | Read everything | Read the index only | Search, then open two |
|---|---|---|---|
| 100 | 21,577 | 2,816 | about 680 |
| 1,000 | 210,335 | 27,039 | about 740 |
| 5,000 | 1,069,753 | 144,765 | about 820 |

The last column is an estimate. Search accuracy has only been measured with placeholder questions: the right note was in the top three for 10 of 10 questions that used the same words as the note, and for 5 of 10 that used different words.

All 237 automated tests passed on Windows 11 with Python 3.14.

```bash
pip install playwright      # needed for the page tests, together with Chrome
python -m pytest -q
python bench/search_eval.py
```

[docs/TESTING.md](docs/TESTING.md) (Korean) explains how each number was measured and what is still unverified.

## Project layout

```
Onthread/
├─ store.py            saves, indexes and searches notes
├─ server.py           the four MCP tools
├─ brief.py            the short memory for new sessions and agents
├─ hook.py             Claude Code hooks
├─ setup_project.py    connects the server and hooks to a project
├─ transfer.py         import and export
├─ artifact/           the page and its tests
├─ bench/              search accuracy and token measurements
├─ docs/               specification, design, test report, images
└─ test_*.py           tests for the store, server, hooks and merging
```

The documents below are in Korean.

| Document | Content |
|---|---|
| [START.md](START.md) | Steps to install and to work on this repository |
| [docs/SPEC.md](docs/SPEC.md) | Requirements, acceptance criteria and plan |
| [docs/DESIGN.md](docs/DESIGN.md) | Structure, rules and the reasons behind them |
| [docs/TESTING.md](docs/TESTING.md) | Tests, measurements and known problems |

## Limits

- This is an early version. The storage format and commands may change.
- The page, the note types and the server messages are only in Korean.
- The AI can forget to save something. How often that happens has not been measured yet.
- Search can miss a note that means the same thing in completely different words.
- Nothing checks that a sentence recorded as the user's words was really said.
- The vault guard matches strings, so it can be bypassed. It prevents accidents and is not a security boundary.
- The phone page and the PC are merged only when you move a file between them.

## License

[MIT](LICENSE)
