# Specification

As of 2026-12-27.

## What this is

Onthread is a **long-term memory** shared by many sessions and agents. It saves and links what came up in conversations and what was done in projects, and finds it again with few tokens.

| Tool | Question it answers |
|---|---|
| Onthread | What did we do before and why, and where did we get stuck? |
| DevGraph (a separate development tracker) | What should be done now, and is the work still in scope? |

Neither tool reads the other's code or files. Progress, tests and approvals live only in DevGraph.

## The shape of memory

```
Talk and ideas:  topic → record, idea → details
Projects:        project → shared or area → request → decision → task, issue
```

- **Shared** means a project note without an area. Requests and decisions that apply to the whole project go here. Memory belongs to the project, not to an agent. The lead (the main session) gets the whole outline, and an area agent gets its own area plus what is shared.
- A **request** is something the user said about a project. The original words are kept, with their meaning in one line.
- An **area** can be a field such as UI or server, or the role of an agent. There is no fixed list.
- A **relation** is the meaning of a link. There are only four. A link without a meaning is also allowed.

| Relation | From A to B | Example |
|---|---|---|
| `reason` | A was done because of B | task → decision |
| `solves` | A fixed B | task → issue |
| `replaces` | A takes the place of B | new decision → earlier decision |
| `follows` | A is work that came after B | task → task |

## Requirements

| ID | Title | What is needed | Acceptance criteria | Status |
|---|---|---|---|---|
| REQ-001 | Saving by just chatting | Notes are sorted and saved automatically while the user simply chats | In Claude chat and in Claude Code, at least 19 of 20 ideas, decisions and finished tasks are saved without being asked. GPT comes in through conversation files (M2) | Not measured |
| REQ-002 | Links and a graph | Notes are linked and shown as a graph | On a phone, the user can open the graph and follow the links from an idea to a task | The page exists. Not yet checked on a phone |
| REQ-003 | Fast and accurate search for models | A model finds notes quickly and accurately | With 1,000 notes, one search reads at most 1,000 tokens, and the right note is in the top three for at least 18 of 20 real questions | The amount read is met (about 740 for a search and opening two notes, estimated). Accuracy is 15 of 20 with placeholder questions |
| REQ-004 | Staying on the development goal | Work does not drift because progress or detailed goals were forgotten | Checked in DevGraph | Moved to DevGraph |
| REQ-005 | Connecting Claude and GPT conversations | Conversations from both are sorted and linked by similar topic | Import 10 GPT and 10 Claude conversations. Those about the same subject appear linked to the same topic. The user judges whether the links are right | Pasting text only |
| REQ-006 | Automatic approval | Work that meets the conditions is approved without a person | Checked in DevGraph | Moved to DevGraph |
| REQ-007 | One store | All records come together in one place | A note written on the phone appears on the PC and the other way round, and no note is lost on either side | The code is done. Not yet checked between a real phone and PC |
| REQ-008 | Quick browsing for people | People and new models can skim the notes easily | Searching for 20 real questions on the phone page puts the right note in the top three for at least 18 | Not measured. The numbers are provisional |
| REQ-009 | A new session knows past work | A new session knows what was done before | In at least 9 of 10 new sessions, the AI states the project's current situation and past decisions correctly without a new explanation from the user | The hooks exist. Not yet checked with a real AI (S3) |

## Order of work

### S1. The base of long-term memory (done 2026-12-27)

**Remove development tracking**

- Drop writing and approving specs (`tracker.py`, `write_spec`, `start_work`), importing tasks (`tasks.py`), and recording messages for automatic approval.
- Drop the note types goal, requirement and change proposal, and the fields for status, acceptance criteria, evidence and parent.
- Keep the hook that stops an AI from editing the note folder directly, and the block that leaves imports to people.

**Add projects, areas and relations**

- The types are project, area, topic, record, idea, mechanism, decision, issue, task and log. A `task` says what was done, why, and the result. It has no progress status.
- A note has one area. An area belongs to a project. The same name in another project is another area.
- Areas that differ only in case or spacing are the same area. When a new area is created, the AI is told the existing ones so it can fix a name that means the same.
- Any note can keep the user's original words. Nothing checks that they really came from the user.
- Links and relations can be added after a note is saved.
- A search can be narrowed to a project and an area.
- Search results show relations. **A note that was replaced shows the ID of the note in force, and that note comes first among the linked notes.** Without this, a new session would trust a decision that has already changed.

**Earlier notes**

- IDs, content and links stay as they are. Goals and requirements are read as decisions (drafts and change proposals as ideas), and tasks stay tasks.
- The parent becomes a `reason` relation. Acceptance criteria, evidence and the old status go at the end of the body.
- Files in the old format can still be imported. Files are written in the new format.

### S2. Hooks (done 2026-12-27)

| When | What is added |
|---|---|
| A session starts, or right after compaction | The outline: project summary, areas with note counts, the last 3 requests, the last 3 pieces of work with dates, open issues, decisions still in force, and when to search. Within 900 characters (proposed by the AI) |
| A subagent starts | If its name contains an area, only that area and what is shared. If the name says nothing, as with `general-purpose`, a short outline (500 characters). Both say to save before finishing |
| Work ends | One reminder, only if files changed and no note was saved. Subagents are not held back |
| The user speaks | Nothing. If the AI often forgets to search, showing only titles will be reconsidered |

Hooks work only in Claude Code. Other apps rely on the MCP instructions alone.

### S3. Connect it and measure

- Connect Claude Code on this PC, and for one week compare what should have been saved in real work with what was saved.
- See whether one area splits into several names, and whether a new session knows past work.

### S4. Page (done 2026-12-27)

- Add the map project → area → task, with relations on the lines.
- Back up the saved notes before replacing the page of an artifact that is already in use.

### S5. Separate projects from talk (done 2026-12-27)

**Two panes**

- Split the page into a project pane and a talk pane. The store stays one. Flow, graph, list and menu show only the notes of the chosen pane. Search covers both panes, or one project if a project is chosen.
- Notes with a project appear only in the project pane. Notes without one, or in `Unsorted`, appear only in the talk pane. A topic shows how many of its notes are in the project pane.
- A link to a note in the other pane is written on the block ("From talk", "Continued in project"). Selecting that note opens its pane.
- The pane a text is sent from decides where it goes. From the talk pane it is always talk. With a project chosen, it goes to that project. Only the project pane with "All projects" lets the AI choose. The input box says where the text will go.
- If the AI judges a text sent from "All projects" to be talk, the talk pane is shown.

**Requests**

- Add the type `request` (ID prefix ASK). It is not saved without the user's words. Nothing checks that they really came from the user.
- Keep only things the user asked for, complaints and changes of direction. Leave out words like "continue" and anything with a password or key. Messages are not collected automatically.
- Decisions and work that came from a request are linked with `reason`, so the page shows what the user said → decision → work. A request with nothing linked says "No linked work yet". Nothing judges whether it is finished.

**Shared**

- The page has a place for shared notes at the top of each project.
- A new session gets the last 3 requests in the original words. An area agent gets the recent requests of its own area and the shared ones, plus 3 shared decisions. The numbers were proposed by the AI.

### S6. English names (done 2026-12-27)

The public repository is in English by default, so the note types, the relations and the text on the page are changed to English.

- The types are `project`, `area`, `topic`, `request`, `record`, `idea`, `mechanism`, `decision`, `issue`, `task` and `log`. The relations are `reason`, `solves`, `replaces` and `follows`. ID prefixes do not change.
- Notes and exported files that use the Korean names can still be read. They are converted when read, and a note is saved in English when it is edited. Nothing is rewritten in bulk. When phone and PC are merged, two notes that differ only in the language of these names are the same note.
- Titles and contents are not translated. When the page asks Claude to sort a text, it asks for notes in the language of that text.
- `미분류`, which holds talk that belongs to no project, becomes `Unsorted`, and the topic folder becomes `Topics`. Existing files are not moved.

### S7. English messages and documents (done 2026-12-27)

- The MCP instructions, tool descriptions and answers, the text hooks add, error and terminal messages, `docs/`, code comments and `CLAUDE.md` are in English.
- The AI is told to write notes in the language the user writes in. English instructions must not turn Korean notes into English ones.
- The length limits of the text hooks add stay the same.
- Labels already written into the body of earlier notes (`완료 기준`, `확인한 것`, `예전 상태`) stay, because they are content. Changing them would make the same note look different on the phone and the PC.

### S8. One name (done 2026-12-27)

The project was first called goal-memory. That name is replaced everywhere, so what people approve and see matches Onthread.

- The MCP server is `onthread`, the default note folder is `~/onthread-vault`, and the settings are `ONTHREAD_DIR` and `ONTHREAD_PROJECT`.
- Running setup again removes this server's entry under any earlier name, so it is not connected twice.
- An existing `~/goal-memory-vault` is not moved. Its owner renames the folder, or passes it with `--vault`.

### M2. Import conversation files (REQ-005)

The format is decided after seeing a real export file from the user. **This does not start before that file arrives.**

- Keep each conversation as it is, and let the sorted notes point to it.
- If a note with the same content exists, link to it instead of creating another.

### M3. Search accuracy (REQ-003, REQ-008)

- Replace `bench/queries.json` with 20 real questions from the user and measure first. Search for the same questions on the phone page and measure separately, because the page uses different search code from the PC.
- If fewer than 18 succeed, add embeddings and measure again. Keep them only if the combined result beats word search alone.
- Before that, tell the user whether the chosen embedding model supports Korean and whether note contents leave the computer.

## Already built (rules that stay)

**Topics and saving**

- Stories from daily life and work are `record`. A text that cannot be split, or that arrives when Claude is not available, is also kept as a `record`.
- Topics are not tied to a project. The AI gives one topic, or two only when a note truly belongs to two fields. People can write as many as the store allows.
- Notes without a topic can be sorted all at once on the page, and undone all at once.

**Search**

- The ranking is left alone. Notes linked directly to the top 3 results are added as one-line summaries, up to 3 per result and 5 in all, most recently edited first. The numbers were proposed by the AI.
- Links are not followed through projects. They are followed through topics and areas only when the search found that topic or area itself. A search within a project does not add notes from other projects.

**Merging phone and PC**

- A note is recognised by its ID and creation time. If IDs clash, one gets a new ID and its links are updated. Projects and topics with the same name, and areas with the same name in the same project, count as one.
- Notes changed on both sides are shown, not overwritten. If any note in a file is wrong, nothing is written. On the page, an import can be undone in one step.

**Page**

- Lines in the flow are real links. There are no fixed stages. A note with several topics is drawn once and its lines meet there. On a phone, the other topics get a short block too.
- No note goes missing silently. Notes without a topic hang from "No topic", and folded notes show how many there are.
- Lines do not pass behind other blocks, and blocks do not overlap. On a phone, no sideways scrolling is needed.
- A wide screen has three parts: menu on the left, map in the middle, note on the right. Flow, graph, list and menu use the same color for the same type.

## Out of scope

- Managing progress, running tests and approvals. DevGraph does that.
- Saving from GPT automatically. It needs a remote server, so for now it is limited to importing conversation files.
- A separate graph database. The links are in the markdown.
- Notes per function or file. They go wrong every time the code changes.
- Several users, logins and remote servers. The phone uses the artifact.

## Not decided yet

1. Are the numbers in REQ-008 (18 of 20, top three) right?
2. When the same note was edited on both sides, is asking the right choice, or should the latest edit win automatically? For now it asks.
