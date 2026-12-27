# Onthread

A long-term memory that saves and links thoughts from conversations and work done in projects as notes. Development tracking is done separately by DevGraph.
Answer the user in Korean, briefly and directly. Give no groundless praise, and say so when something was not checked.

## Commands

- All tests: `python -m pytest -q`
- Page tests only: `python -m pytest -q artifact`
- Search accuracy: `python bench/search_eval.py`
- Amount read: `python bench/tokens.py && node bench/count.js` (needs `npm i gpt-tokenizer`)

## Order of work

1. Read the current piece of work and its requirements in `docs/SPEC.md`. When changing the structure, also read `docs/DESIGN.md`.
2. If DevGraph is connected, track the work with it. Start with `dev-task begin`, write a failing test first, then record the failure with `dev-task red`.
3. Implement it. Do not change the tests after recording. If a test is wrong, stop and tell the user.
4. Commit together with the report and finish with `dev-task finish`. Only the user uses `--confirm`. If a measurement changed, also update `docs/TESTING.md`.

## Rules

- Do not add features that are not in the specification. If one seems necessary, ask.
- This is a public repository. Never put the user's original words, real notes, or personal emails and addresses into files or commit messages. Original words go only into `private/`, which git ignores. Documents carry only the meaning.
- Split commits by piece of work. Write messages in English in the Conventional Commits format (`feat(store): ...`, `fix(artifact): ...`, `docs: ...`), and say in the body what changed and why. Do not add names of AI tools or co-author lines.
- Markdown files are the source, and `.index.db` is an index that can be deleted. Never create information that exists only in the index.
- Notes are saved through `Store.save` and `Store._write`. IDs are assigned only while holding the lock.
- Imports (`transfer.py import`) are run by a person in a terminal. Do not make them an MCP tool.
- Add a new dependency only after giving the reason and getting permission.
- `~/goal-memory-vault` holds real records. Run tests only in temporary folders.
- The rules for merging notes exist identically in `transfer.py` and `artifact/index.html`. Change both together.
- Keep `artifact/index.html` a single file. External requests are blocked, saving uses only `claude.use("db")`, and sorting uses only `claude.use("sample")`. Note contents go on screen through `esc()`.
