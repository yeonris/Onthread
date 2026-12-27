"""Connect the MCP server and hooks to a project. Running it again does not duplicate anything."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except json.JSONDecodeError as e:
        sys.exit(f"Stopped: {path} is not valid JSON: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="folder of the project to connect")
    ap.add_argument("--project", required=True, help="project name to use in the notes")
    ap.add_argument("--vault", default="~/onthread-vault", help="folder to save notes in")
    a = ap.parse_args()
    repo, vault = Path(a.repo).expanduser().resolve(), Path(a.vault).expanduser().resolve()
    if not repo.is_dir():
        sys.exit(f"No such folder: {repo}")
    if vault.is_relative_to(repo):
        sys.exit("Keep the note folder outside the project folder.")
    mcp_file, set_file = repo / ".mcp.json", repo / ".claude" / "settings.local.json"
    mcp, settings = load(mcp_file), load(set_file)
    servers = mcp.setdefault("mcpServers", {})
    for name in [n for n, s in servers.items() if str(HERE / "server.py") in s.get("args", [])]:      # remove this server under any earlier name
        del servers[name]
    servers["onthread"] = {
        "command": sys.executable, "args": [str(HERE / "server.py")],
        "env": {"ONTHREAD_DIR": str(vault), "ONTHREAD_PROJECT": a.project}}
    script = str(HERE / "hook.py")
    handler = {"type": "command", "command": sys.executable, "timeout": 30,
               "args": [script, "--vault", str(vault), "--project", a.project]}
    hooks = settings.setdefault("hooks", {})
    for event, groups in list(hooks.items()):        # remove hooks added earlier
        hooks[event] = [g for g in groups if not any(script in h.get("args", []) for h in g.get("hooks", []))]
        if not hooks[event]:
            del hooks[event]
    for event, matcher in (("SessionStart", "startup|clear|compact"), ("SubagentStart", ""),
                           ("PreToolUse", "Edit|Write|NotebookEdit|Bash|PowerShell"),
                           ("PostToolUse", "Edit|Write|NotebookEdit|mcp__onthread__save_note|mcp__onthread__update_note"),
                           ("Stop", "")):
        hooks[event] = hooks.get(event, []) + [{**({"matcher": matcher} if matcher else {}), "hooks": [handler]}]
    set_file.parent.mkdir(exist_ok=True)
    for path, data in ((mcp_file, mcp), (set_file, settings)):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Saved:", path)
    print("Both files contain paths from this computer, so keep them out of git.")


if __name__ == "__main__":
    main()
