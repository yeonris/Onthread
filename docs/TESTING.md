# What was tested and what was not

2026-12-26, Linux, Python 3.13, mcp 2.3.0, Claude Code 2.1.358, headless Chrome.

The automated tests and the search accuracy were run again on 2026-12-27 on Windows 11 with Python 3.14 and headless Chrome.

## Automated tests: 250 passed

| File | Count | What it checks |
|---|---|---|
| `test_store.py` | 31 | Links and search, adding linked notes, topics, areas, the four relations, a replaced note pointing to the one in force, picking up files edited in Obsidian, rebuilding the index, dangerous titles, three sessions saving and editing at once, retrying files that are briefly locked, notes stored with Korean names |
| `test_server.py` | 21 | A real MCP connection, the text returned to the AI, hints about areas, topics and requests, the memory given to sessions and agents, the reminder about unsaved work, blocking the note folder and imports, Windows paths, setup, no Korean in messages |
| `test_transfer.py` | 50 | Import and export, clashing IDs, edits on one or both sides, areas and relations, the old format, Korean names, broken files, rolling back after a failure halfway |
| `artifact/test_page.py` | 148 | Sorting and undoing, saving without Claude, areas and relations, notes in the old shape, search, sorting into topics, the project and talk panes, requests and shared notes, lines on the map, overlaps, moving and zooming, the left menu, the color key, the property table of a note, import and export, exchange with the PC, notes stored with Korean names, no Korean left on screen. Each at phone and PC size |

## Seen in real Claude Code

2026-12-27, Windows 11, Claude Code 2.1.358. Real Claude Code was connected to a **fake model that only gives fixed answers** and run in a temporary folder. This confirms the connection, but not how a real AI behaves when it reads these texts. The messages were still in Korean at that time.

- The outline and the MCP instructions were in the first request.
- A subagent named `server-dev` got only the memory of the `server` area.
- After a file was created with a command, ending the work gave one reminder, and `save_note` then saved a note with an area and a relation.
- Creating a file in the note folder with the file writing tool was blocked.

## Measurements

Amount read (tokens, GPT tokenizer, generated notes). "Search, then open two" is an **estimate** for results that include linked notes. This PC has no tokenizer, so the earlier measurements (488, 534, 534) were multiplied by the growth in characters. The other two columns were measured before links were added. After areas and relations were added, the same notes gave the same number of characters for searching and opening. Notes with many relations read slightly more. All of this was measured with Korean messages. It was not measured again after they became English.

| Notes | Read everything | Read the index only | Search, then open two |
|---|---|---|---|
| 100 | 21,577 | 2,816 | about 680 |
| 1,000 | 210,335 | 27,039 | about 740 |
| 5,000 | 1,069,753 | 144,765 | about 820 |

Search accuracy (21 notes, **placeholder questions written by an AI**, in Korean):

| Questions | Top 3 | Top 8 | With linked notes |
|---|---|---|---|
| 10 that use the same words as the note | 10 | 10 | 10 |
| 10 that use different words | 5 | 7 | 7 |

For these questions, adding linked notes found nothing new. This was measured after the sample notes were rewritten for publication. Before the rewrite the second row was 6, 8, 8, so the wording of the notes changes the result by about this much.

An example that missed the top 3: asking for "챗지피티에서 한 얘기 합치기" (merging what was said in ChatGPT) does not find "Claude와 GPT 대화 연결" (connecting Claude and GPT conversations). There are only 21 notes, so it could get worse with more.

Time taken by hooks (1,500 notes, including starting Python): 0.48 s at session start, 0.35 s at subagent start, 0.13 s for each tool use, 0.25 s at the end. Measured again with 400 notes after requests were added: 0.23 s, 0.23 s, 0.13 s and 0.14 s.

Page (2,000 notes, 6 areas, Chrome on a PC, measured once): 34 ms to switch to the flow, 412 ms to switch to the list.

## Problems found and fixed along the way

- Asking a subagent to save at the end changed its last message to "nothing to keep", and its real report was lost. Now only the main session is asked at the end.
- Switching panes after viewing the graph caused an error while drawing lines to points that had been removed. The lines are now removed too.
- When two sessions saved at once, IDs clashed and notes were missing from the index (2 of 80). Saving is now locked, with a test.
- On Windows, saving and editing failed when several sessions read and replaced the same file (32 times in 15 seconds with four sessions). Locked files are now retried for up to 3 seconds, and temporary file names no longer clash. Under the same conditions there were 0 failures, and also 0 with two groups of four sessions running together for 20 seconds.
- Drawing every task and decision made the map so long that the topics were off screen when it first opened. It now opens at the height where the first topic is visible.
- The English wording was longer than the Korean, so within the same character limit a session got fewer notes and one of the user's requests was cut. The wording was shortened until as many notes fit as before.

## Known problems

1. **The guard matches strings.** A command split into pieces gets past it. It prevents mistakes and is not a security boundary.
2. If two sessions edit the same note at once, the last write stays. If one changes a topic, area or link at the moment the other edits the content, that change can be lost. This is known from reading the code and has not been measured.
3. Areas that mean the same but are spelled differently (UI, screen) are not merged. The AI is only told about them.
4. There is no tool for removing a link or relation. Edit the file directly.
5. A note's project cannot be changed. The AI can choose wrongly for text sent from the project pane with "All projects". Undo or delete it and send it again. All notes from one text go to the same place.
6. The page only shows relations and cannot edit them. They are added only when a text is sent and sorted.

## Not verified

- Whether a real AI saves what is worth keeping without missing things, and gives fitting areas and relations
- Whether a real AI picks out requests without missing any, copies the user's words unchanged, and tells shared from area correctly
- Whether the AI in a new session searches when it should after reading the memory it was given, and follows the reminder to save
- How a real AI behaves with the English instructions, tool descriptions and sorting prompt. They say to write notes in the user's language, but this was checked only with fixed answers
- Whether a real AI sorts topics well. In the first trial two notes produced five topics, so the rule was reduced to one topic. It has not been tried since
- Import and export between the real artifact and a real note folder
- Whether the artifact in the real app sorts everyday stories into records, and whether pinch zoom works
- How the graph looks in Obsidian
- Using it with real Claude Code on Windows (only the automated tests passed), and macOS
- Real conversation exports from ChatGPT and Claude
