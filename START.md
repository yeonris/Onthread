# Getting started

## Using it

You need Python 3.11 or later and git.

```bash
git clone https://github.com/yeonris/Onthread.git
cd Onthread
python -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python setup_project.py --repo /path/to/your/project --project "Project name"
```

On Windows, use `venv\Scripts\python` instead of `venv/bin/python`. The automated tests passed on Windows 11, but these install steps have not been followed there exactly as written.

Run `claude` in your project folder and approve the `goal-memory` server.

## Working on this repository

Keep the copy you use apart from the folder you edit. If they are the same folder, breaking the server while editing also stops your memory.

```bash
pip install -r requirements.txt pytest playwright
python -m pytest -q
```

The page tests need Chrome and are skipped without it. Read `CLAUDE.md` and `docs/SPEC.md` first.
Notes and exported conversations can contain personal information, so do not commit them. Git ignores `private/`.
