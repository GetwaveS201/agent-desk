"""Where the desk keeps its things, and the settings. Nothing about you is in the code: it all comes from settings.json (see README) and the data folder."""
import json
import os
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WIN = os.name == "nt"
QUIET = {"creationflags": 0x08000000} if WIN else {}   # no black window

DEFAULTS = {
    "home": "~/.agent-desk",          # the data folder: the database, keys, rules, memory. Never inside a repo
    "port": 8777,
    "app": "Agent Desk",
    "owner": "the owner",             # what the agents call you
    "folders": {"work": "~/agent-desk-work"},   # the only folders a job may work in, by name
    "origin": [],                     # names of folders that follow GitHub: a job starts from the newest main there, and its branch desk/<card> is pushed there after each turn
    "agents": {},                     # change an agent, or add one: see agents.py
    "at_once": 3,                     # agents working on this computer at the same time
    "per_hour": 40,                   # new jobs an hour, all agents and loops together
    "max_minutes": 60,                # one turn of one agent
    "team": {"at_once": 4, "now": 80, "week": 70},   # teams: turns at the same time, and they rest when this much (percent) of your plan's 5 hours or week is used, so the rest is yours
    "helpers_answer": False,          # may an agent answer a waiting card for you? Never money or deleting
    "closed": [],                     # places a debate may never read, as part of a path or an address, like "/.ssh" or "127.0.0.1:9000"
    "keep_env": [],                   # names of environment keys an agent may see, like ANTHROPIC_API_KEY. Using a key costs money per use
    "talk": False,                    # the Talk button: say a job out loud. The first start with it gets a speech model (about 900 MB)
    "memory": True,                   # the shared notes (memory/*.md)
    "rules_file": "rules.md",
    "door": "",                       # your relay's address, only for agents that live in the cloud, like the Muse app
    "claude_project": {},             # {"url", "task", "code_sha256"}: open Claude's jobs as threads in a claude.ai project instead
    "extra": "",                      # a python file with tools of your own
}


def load() -> dict:
    f = Path(os.environ.get("AGENT_DESK_SETTINGS") or HERE / "settings.json")
    got = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    odd = set(got) - set(DEFAULTS)
    if odd:
        sys.exit(f"settings.json: I do not know {', '.join(sorted(odd))}")
    s = {**DEFAULTS, **got}
    s["team"] = {**DEFAULTS["team"], **s["team"]}
    s["home"] = Path(os.environ.get("AGENT_DESK_HOME") or s["home"]).expanduser()
    s["port"] = int(os.environ.get("AGENT_DESK_PORT") or s["port"])
    s["folders"] = {k: Path(v).expanduser() for k, v in s["folders"].items()}
    if set(s["origin"]) - set(s["folders"]):
        sys.exit("settings.json: origin names a folder that is not in folders")
    return s


S = load()
HOME, PORT, APP, OWNER = S["home"], S["port"], S["app"], S["owner"]


def key(name: str) -> str:
    """A secret made here once and kept in the data folder, readable by you only."""
    HOME.mkdir(parents=True, exist_ok=True)
    f = HOME / f"{name}.key"
    if not f.exists():
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as w:
            w.write(secrets.token_urlsafe(32))
    return f.read_text().strip()
