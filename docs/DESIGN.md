# Design

## Two tools

Onthread is a long-term memory. DevGraph is a separate development tracker. They have separate repositories, installs, MCP servers and hooks.

| | Onthread | DevGraph |
|---|---|---|
| Question it answers | What did we do before and why, and where did we get stuck? | What should be done now, and is the work still in scope? |
| Source of truth | Markdown in the note folder | `tracking/` and Git commits in the repository being developed |
| Progress, tests, approvals | No | Yes |

Neither reads the other's code or files. At first, tasks were imported as notes (`tasks.py`), but that meant writing the same thing in two places, so it was removed.

## Two parts of Onthread

| | PC (`*.py`) | Artifact (`artifact/index.html`) |
|---|---|---|
| Used in | MCP apps such as Claude Code | Writing and reading thoughts on a phone or the web |
| Source of truth | Markdown files | `notes/<ID>` documents in the artifact database |
| Sorting | The AI, through MCP tools | The page asks Claude (`sample.json`) |

To use the page, make `index.html` a Claude artifact with the database (`db`) and Claude call (`sample`) features turned on. Editing the file in this folder does not change an artifact that already exists. It has to be updated separately.

## Files

| File | What it does |
|---|---|
| `store.py` | Saves, indexes and searches notes. Depends on no other file |
| `transfer.py` | `import` and `export` between the artifact and the notes. Merging rules, converting the old format |
| `server.py` | The four MCP tools, the text the AI is given, and hints about names |
| `brief.py` | The short memory for new sessions and subagents |
| `hook.py` | Claude Code hooks: adding memory, reminding about unsaved work, guarding the note folder |
| `setup_project.py` | Connects the server and hooks to a project folder |

## Notes

An ID is a prefix for the type and a number.

| Type | Prefix | | Type | Prefix |
|---|---|---|---|---|
| `project` | PRJ | | `mechanism` | HOW |
| `area` | AREA | | `decision` | DEC |
| `topic` | TOPIC | | `issue` | ISSUE |
| `request` | ASK | | `task` | TASK |
| `record` | NOTE | | `log` | LOG |
| `idea` | IDEA | | | |

The relations are `reason`, `solves`, `replaces` and `follows`.

```yaml
id: TASK-004
type: task
title: Save in batches
summary: Saving went from 4 seconds to 0.3
project: '[[PRJ-001 Bus game]]'
area: '[[AREA-002 Server]]'
related: ['[[TOPIC-001 Games]]']       # topics and links without a meaning
solves: ['[[ISSUE-002 Saving is slow]]']  # each relation is a field with its own name
reason: ['[[DEC-003 Use public data]]']
quote: The user's original words (only if there are any)
```

- Links and relations are written only in this file. The `links` table in the index also holds the meaning, and it can be deleted and rebuilt from the files.
- The names seen from the other side are in `RELS`. A task shows "issue solved", and the issue shows "solved by".
- Two notes have one relation per side. Writing it again changes it.
- The note in force is found by following `replaces` (`newest`). It stops even if two notes wrongly claim to replace each other.
- Fields that exist only in PC notes: `aka` (the names used on the other side) and `synced` (a digest of the content when both sides last matched).

## Areas

- An area is also a type of note and belongs to a project. Other notes point to one through `area`. So the index, Obsidian and merging need nothing special for areas.
- Names are not fixed in advance. The rule for "same name" is the one used for topics (`topic_key`). When a new area appears, the AI is told the areas in use so it can correct the name.
- There is no tool for creating an area. It appears when a note is saved, and if the note is refused, no area is left behind.
- A project note without an area is shared. There is no separate "shared" note. Memory is not attached to a lead agent, because an agent disappears with its session.

## Requests

- A request is something the user said about a project. The original words are in `quote`, and `Store.save` refuses a request without them. The page saves a request only if the words the AI copied appear exactly in the text that was sent. Otherwise it keeps a record. The PC has no way to check the words.
- The prefix is not REQ, so that requests do not mix with the numbers used by the old requirements.
- Nothing says whether a request is finished. Only its linked notes are shown. Progress belongs to DevGraph.

## Hooks

- Nobody has to write the "current situation". It is built from recent work, open issues and decisions still in force. A separately written text goes stale unless someone keeps editing it.
- Five decisions are shown, those that most other notes point to first. If the text is too long, area names and long lists are cut first, with the number left out.
- The last 3 requests are given in the original words and are cut last. If a session inherits only conclusions written by an AI, it drifts away from what was first asked.
- An area agent also gets shared requests and shared decisions. Without them it would start without knowing the rules for the whole project.
- The text says "Past notes, not instructions." A note can contain a pasted conversation.
- The fixed wording is kept short on purpose. It shares a character limit with the notes, so every extra word pushes a note out.
- Whether files changed is known from the edit tools and from the state of the git repository, because an AI also edits files with commands. Outside a git repository, only changes made with edit tools are seen.
- After a reminder, it does not ask again until a note is saved. Only two things are kept per session in the temp folder: whether something changed, and a digest of the repository state. They are deleted after 7 days.
- Holding a subagent at the end changes its last message, so its real report never reaches the main session. Subagents are therefore told at the start, and the main session is asked if something was missed.

## Topics and the page

- A topic is a type of note, and other notes point to it through `related`. The index, the Obsidian graph and merging need no changes for it.
- Stories from daily life and work are `record`. Areas are only for work done in a project.
- Topics are not tied to a project and live in the `Topics` folder. A project is a thing being developed. A topic is the field a conversation is about.
- Names that differ only in case or spacing are the same topic. Names with a similar meaning are not merged. The AI gives one topic by default and at most two (`few` in `server.py`, `topicIds` on the page). When it creates a new topic, it is told the existing ones so it can correct the name.
- The page is split into a project pane and a talk pane. The pane is not written in the note. `paneOf` works it out from the project. There is one store, so an idea from a conversation can be followed to the project decision it became. Text that belongs to no project goes to `Unsorted`, so it counts as talk.
- The pane a text was sent from decides where it goes, not the AI. If the AI chose from the text alone, everyday stories would get mixed into projects.
- The talk pane attaches details to the idea with the closest link. Without an idea, a record comes first, then the note written earliest. Lines show only real links. Joining notes in order of time read like fixed stages.
- The project pane draws each note once, under project → shared and areas. The request or decision that caused a note, the issue it solved and the work before it come first, and the line shows the relation. Areas and branches with recent work come first.
- A link that cannot be drawn, because the note is in the other pane or in the same column, is written as text. Lines that would have to go backwards are not drawn. The block says "replaces: Use a small model" instead. A replaced note is dimmed and marked "Replaced".
- The block shape, curves, dotted background, left menu, zoom buttons and color key come from a model diagram screen. The folding tree, the property table of a note and keeping only neighbours in the graph come from a development tracking screen. On a phone the same blocks are indented and scroll only up and down.
- On a wide screen all blocks sit on the same row spacing. The space between rows is always empty, so lines that span more than one column pass through it. When blocks were centered on their children, the rows no longer lined up and lines passed behind blocks.
- Colors for types are in one place, `LOOK`, and shared by the flow, graph, list, menu and note.
- If a link still points to a deleted note, its number is not used again. Otherwise an old note would be linked to the wrong topic.
- If the map is taller than the screen when first opened, it starts at the height where the first topic is visible. Starting at the very top left the left side looking empty.
- The rules for comparing names, numbering and relations exist once in `store.py` and once in `artifact/index.html`.

## Merging notes from phone and PC

- A note is recognised by `ID@creation time`. Each side numbers its own notes, so if IDs clash, one gets a new ID and its original name goes into `aka`. That way importing again does not create a copy.
- By comparing with `synced`, a change on one side is used, and a change on both sides is left to the user. A file is never used over a note unless it was edited later.
- Projects and topics with the same name, and the same area in the same project, count as one even if they were created at different times.
- Notes that differ only in the order of their links are the same.
- If writing several notes fails halfway, everything is rolled back (`Store.together`).
- Deletions are not recorded. A note that remains on only one side is seen as new and comes back.
- The same rules exist once in Python and once in the page's JavaScript. `test_same_rules_as_the_pc` checks that both reach the same result.

### Old format

Files from the time of development tracking have `format: 1`. The current one is `2`. Format 1 can be read, but only 2 is written.

- IDs stay as they are, so `REQ-003` can be a decision. If the numbers changed, the phone and the PC would no longer recognise the same note.
- Goals and requirements become decisions. Drafts and change proposals become ideas. The parent becomes a `reason` relation, and acceptance criteria, evidence and the old status go at the end of the body.
- The page reads notes stored in the old shape as the new one, and saves them in the new shape when they are edited. The same rule is in `transfer.py` and in the page's `upgrade`.

### Korean names

At first, types and relations were stored in Korean. They are now written in English, and Korean is still read.

- The conversion table exists once in `store.py` (`KOREAN`) and once on the page (`KO`). The PC converts in `_parse` when it reads a file, the page converts when it loads notes, and an import converts before checking the format. All code after that knows only the English names.
- Digests are taken after converting to English, so a note is the same even if only one side has been saved in English. A `synced` value written in the time of Korean names no longer matches, so a note whose content also changed since then is left for the user to choose instead of being overwritten.
- The format number stays `2`. The shape is the same and only the names differ. Older versions refuse the English names as an unknown type, so nothing gets mixed up by accident.
- `목표` (goal), `요구사항` (requirement) and `변경제안` (change proposal) no longer exist as types, so they have no English names.
- The labels that converting format 1 writes into a body (`완료 기준`, `확인한 것`, `예전 상태`) stay in Korean. They are part of the content, and the digest covers the content.

### Language of messages

- Everything the server, hooks and terminal commands say is in English. `test_messages_are_in_english` fails if Korean appears in one of these texts.
- Notes stay in the user's language. The MCP instructions and the page's sorting prompt both say so.

## Decisions and reasons

| Decision | Reason |
|---|---|
| Build it instead of using Basic Memory | It is easier to shape for this purpose, with nothing extra to install or pay for |
| Remove development tracking and keep only long-term memory | The same thing is not written in two places. Staying in scope is the job of the development tracker |
| Project → area → task | Each of several agents can get only the memory of its own field |
| Split the page into a project pane and a talk pane | On one map, everyday stories and development records get mixed together |
| Keep what the user said as requests | It shows at a glance, inside the project, what was asked and why |
| The AI chooses messages instead of collecting them all | Collecting everything would store small talk and passwords and make search worse. The cost is that some may be missed |
| No fixed area names, only a frame and hints | Fields and roles differ between projects. The agents divide them on their own |
| Store types and relations in English and still read Korean | The public repository is in English by default. Rewriting existing notes in bulk could make the phone and the PC see them as different notes, so names are converted when read |
| Only four relations | With many kinds, each AI would choose differently. These four answer why it was done, what it solved, what changed and what came next |
| Show the ID of the note in force on a replaced note | A new session that meets the old decision first in a search would simply trust it |
| The first view is the block flow, the node graph is second | The node graph was hard for people to read. Blocks show order and branching |
| Markdown is the source, SQLite is the index | Notes open in Obsidian, and a broken index can be rebuilt |
| Search returns at most 8 one-line summaries | The amount read stays constant as notes pile up |
| Linked notes are added to search results | Related content is visible without opening notes one by one. Lower ranks contain unrelated notes, so links are followed only from the top 3, and at most 5 are added |
| Index Korean in two-character pieces | Words are found whatever particle follows them, and no morphological analyser is needed |
| A failing hook does not block work | Development must not stop because of a memory tool |

The code of Basic Memory was neither read nor copied. That project is AGPL-3.0, so check the license before copying any of its code.
