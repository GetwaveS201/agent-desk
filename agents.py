"""The agents: how each one is started, how a second message goes into the same thread, and how its words are read.

An agent with a program on this computer is started by the desk ("run"). One without (the Muse app, any cloud agent) takes its jobs itself, with the desk's tools.
Every program is used the way its maker offers it for scripts, signed in as you. The desk never touches a login.

Add any other agent in settings.json, no code needed. {prompt} is the job, {file} a file with the job in it, {session} an id for the thread, {folder} where it works:

    "agents": {"grok": {"name": "Grok", "run": ["grok", "-p", "{prompt}"]}}

"again" is the same for the second message in a thread (none = it gets the whole job again), "args" adds words to a built-in agent's command, "off": true hides one.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from config import HERE, HOME, QUIET, S, WIN

NPM = "APPDATA", "npm/node_modules"
REAL = {"claude": (*NPM, "@anthropic-ai/claude-code/bin/claude.exe"), "codex": (*NPM, "@openai/codex/bin/codex.js"),   # Windows: the real programs behind npm's .cmd files,
        "agy": ("LOCALAPPDATA", "agy/bin/agy.exe")}                                                                    # and one whose installer may not say where it is
DESK = [sys.executable.replace("pythonw", "python"), str(HERE / "bridge.py")]


def _doing(tool, a):
    """What it does right now, in plain words."""
    what = str(a.get("query") or a.get("url") or a.get("file_path") or a.get("pattern") or a.get("command") or "")[:120]
    return {"WebSearch": "Searching: ", "WebFetch": "Reading: ", "Read": "Reading: ", "Edit": "Changing: ", "Write": "Writing: ", "Bash": "Running: "}.get(tool, f"{tool}: ") + what


def _claude(line, got):
    m = json.loads(line)
    if m.get("type") == "stream_event":   # word by word, only for a team's turns
        e = m.get("event") or {}
        if e.get("type") == "message_start":
            got["live"] = ""
        elif (e.get("delta") or {}).get("type") == "text_delta":
            got["live"] = got.get("live", "") + e["delta"]["text"]
            got["say"] = got["live"]
    elif m.get("type") == "assistant":
        for x in (m.get("message") or {}).get("content") or []:
            if x.get("type") == "text" and x["text"].strip():
                got["say"] = x["text"]
            elif x.get("type") == "tool_use":
                got["doing"] = _doing(x.get("name"), x.get("input") or {})
    elif m.get("type") == "rate_limit_event":
        w = (m.get("rate_limit_info") or {}).get("unifiedWindows") or {}
        if w:
            got["room"] = {k: [round(100 * w[n]["utilization"], 1), w[n].get("resetsAt") or 0] for k, n in (("now", "five_hour"), ("week", "seven_day")) if w.get(n)}
    elif m.get("type") == "result":
        u = m.get("usage") or {}
        got["tokens"] = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
        got["session"], got["final"], got["done"] = m.get("session_id") or got["session"], str(m.get("result") or ""), not m.get("is_error")


def _codex(line, got):
    m = json.loads(line)
    if m.get("type") == "thread.started":
        got["session"] = m["thread_id"]
    elif m.get("type") == "item.completed" and (m.get("item") or {}).get("type") == "agent_message":
        got["say"] = got["final"] = m["item"]["text"]
    elif m.get("type") in ("item.started", "item.completed") and (m.get("item") or {}).get("type") in ("web_search", "command_execution"):
        got["doing"] = _doing("WebSearch" if m["item"]["type"] == "web_search" else "Bash", m["item"])
    elif m.get("type") == "turn.completed":
        got["done"] = True
        u = m.get("usage") or {}
        got["tokens"] = (u.get("input_tokens") or 0) - (u.get("cached_input_tokens") or 0) + (u.get("output_tokens") or 0)
    elif m.get("type") in ("turn.failed", "error"):
        said = str((m.get("error") or {}).get("message") or m.get("message") or "")
        inner = re.search(r'"message":\s*"((?:[^"\\]|\\.)*)"', said)   # the server's own answer, as it came
        got["done"], got["error"] = False, (inner[1] if inner else said) + (" (Codex may be too old: npm install -g @openai/codex)" if "model" in said and "not supported" in said else "")


def _antigravity(line, got):
    got["raw"] = got.get("raw", "") + line   # one JSON answer at the end
    try:
        m = json.loads(got["raw"])
    except ValueError:
        return
    got["session"], got["final"], got["error"] = m.get("conversation_id") or got["session"], str(m.get("response") or ""), str(m.get("error") or "")
    got["done"] = not got["error"] and str(m.get("status") or "SUCCESS").upper() == "SUCCESS"


def _text(line, got):
    got["final"] = got["final"] + line


BUILT_IN = {
    "claude": {"name": "Claude", "color": "#d4603a", "read": _claude, "stdin": True, "needs": True,
               "args": ["--permission-mode", "acceptEdits"],
               "run": ["claude", "-p", "--output-format", "stream-json", "--verbose", "--allowedTools", "mcp__desk", "--mcp-config", "{mcp}", "{args}", "--session-id", "{session}"],
               "again": ["claude", "-p", "--output-format", "stream-json", "--verbose", "--allowedTools", "mcp__desk", "--mcp-config", "{mcp}", "{args}", "--resume", "{session}"],
               "turn": ["claude", "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--no-session-persistence", "--setting-sources=", "--strict-mcp-config",
                        "--system-prompt-file", "{system}", "{model}"],
               "model": ["--model", "{}"], "sizes": {"small": "haiku", "medium": "sonnet", "big": "opus"}, "effort": ["--effort", "{}"],
               "only": ["--permission-mode", "dontAsk", "--tools", "{tools}", "--allowedTools", "WebSearch,WebFetch"], "may": ["--allowedTools", "{}"], "web": "WebSearch,WebFetch", "files": "Read,Grep,Glob",
               "signed": ["claude", "auth", "status"], "sign_in": ["claude", "auth", "login"], "join": ["claude", "mcp", "add", "--scope", "user", "desk", "--", *DESK, "claude"],
               "open": ["claude", "--desktop", "--resume", "{session}"], "get": "npm install -g @anthropic-ai/claude-code"},
    "codex": {"name": "Codex", "color": "#10805f", "read": _codex, "stdin": True, "needs": True,
              "args": ["-s", "workspace-write"],
              "run": ["codex", "exec", "--json", "--skip-git-repo-check", "-C", "{folder}", "{codex}", "{args}", "-"],
              "again": ["codex", "exec", "--json", "--skip-git-repo-check", "-C", "{folder}", "{codex}", "{args}", "resume", "{session}", "-"],
              "turn": ["codex", "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--no-subagents", "--no-read-memories", "-C", "{folder}", "{model}"],
              "model": ["-m", "{}"], "sizes": {"small": "gpt-6-luna", "medium": "gpt-6.2-sol", "big": ""}, "effort": ["--effort", "{}"],
              "only": ["{own}", "-s", "read-only", "--web-search", "{web}"], "end": ["-"],
              "signed": ["codex", "login", "status"], "sign_in": ["codex", "login"], "join": ["codex", "mcp", "add", "desk", "--", *DESK, "codex"],
              "link": "codex://threads/{session}", "get": "npm install -g @openai/codex"},
    "muse": {"name": "Muse", "color": "#5a4fd6", "read": _text,
             "args": ["--approval-mode", "never"],   # no pop-ups; its sandbox stays on
             "run": ["muse", "exec", "--session-id", "{session}", "{args}", "--prompt-file", "{file}"],
             "again": ["muse", "exec", "--session-id", "{session}", "{args}", "--prompt-file", "{file}"],
             "join_file": ("~/.config/muse/settings.json", "mcp_servers", {"transport": "stdio", "enabled": True}, {"schema_version": 1}), "link": "https://muse.ai"},
    "antigravity": {"name": "Antigravity", "color": "#1a73e8", "read": _antigravity,
                    "run": ["agy", "--output-format", "json", "{args}", "-p", "{prompt}"],   # without a --mode it takes its own safe one: it may change files in its folder, and what cannot be undone is refused
                    "again": ["agy", "--output-format", "json", "{args}", "--conversation", "{session}", "-p", "{prompt}"],
                    "signed": ["agy", "login", "--status"], "sign_in": ["agy", "login"],
                    "join_file": ("~/.gemini/config/mcp_config.json", "mcpServers", {}, {}), "may_file": ("~/.gemini/antigravity-cli/settings.json", "mcp(desk/*)")},
}
AGENTS = {}
for _id, _more in {**{k: {} for k in BUILT_IN}, **S["agents"]}.items():
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,20}", _id) or _id == "lead":
        sys.exit(f"settings.json: \"{_id}\" cannot be an agent's name. Use small letters.")
    if not _more.get("off"):
        AGENTS[_id] = {"name": _id.capitalize(), "color": "#667085", "read": _text, "args": [], **BUILT_IN.get(_id, {}), **_more}
NAMES = {a["name"]: k for k, a in AGENTS.items()}


def program(name: str) -> list[str] | None:
    """The real program behind a name, as the start of a command. Never a .cmd or .ps1 file: Windows would read parts of a job as commands."""
    own = os.environ.get(f"AGENT_DESK_{name.upper()}")   # tests, or a program in an odd place
    if own:
        return [own]
    if WIN and name in REAL:
        base, *rest = REAL[name]
        real = Path(os.environ.get(base) or "", *rest)
        if real.exists():
            return [str(real)] if real.suffix == ".exe" else [shutil.which("node") or "node", str(real)]
    at = shutil.which(name)
    return [at] if at and not (WIN and Path(at).suffix.lower() != ".exe") else None


def runs_here(agent: str) -> bool:
    """Is it started by the desk? One that needs a program and has none is still "here", so its card can say what to install."""
    a = AGENTS[agent]
    return bool(a.get("run")) and (bool(a.get("needs")) or program(a["run"][0]) is not None)


def clean() -> dict:
    """Keys stay out of what we start (keep_env lets one in); CLAUDE_* and CODEX_* would tie it to the app that started the desk."""
    return {k: v for k, v in os.environ.items() if k in S["keep_env"] or not re.search(r"API_KEY|SECRET|TOKEN|PASSWORD|^CLAUDE(?!_CONFIG_DIR)|^CODEX_(?!HOME)", k)}


def command(agent: str, session: str, folder: Path, prompt: str, card: str, again: bool) -> tuple[list[str], str]:
    """-> (the command, what goes in on its stdin)."""
    a = AGENTS[agent]
    words = a.get("again") if again else a["run"]
    first = program(words[0])
    if not first:
        raise FileNotFoundError(f"{a['name']} is not on this computer." + (f" Install it: {a['get']}" if a.get("get") else ""))
    env = {"AGENT_DESK_CARD": card, **{k: os.environ[k] for k in ("AGENT_DESK_HOME", "AGENT_DESK_PORT", "AGENT_DESK_SETTINGS") if k in os.environ}}
    out = list(first)
    for w in words[1:]:
        if w == "{args}":
            out += a["args"]
        elif w == "{mcp}":
            out.append(json.dumps({"mcpServers": {"desk": {"command": DESK[0], "args": [DESK[1], agent], "env": env}}}))
        elif w == "{codex}":   # the desk's tools for this one run. Values are TOML, and a JSON string is a good TOML string
            for k, v in (("command", json.dumps(DESK[0])), ("args", json.dumps([DESK[1], agent])), ("env", "{" + ", ".join(f"{k} = {json.dumps(v)}" for k, v in env.items()) + "}"),
                         ("default_tools_approval_mode", '"approve"'), ("tool_timeout_sec", "90")):
                out += ["-c", f"mcp_servers.desk.{k}={v}"]
        elif w == "{file}":
            f = HOME / "jobs" / f"{card}.md"
            f.parent.mkdir(exist_ok=True)
            f.write_text(prompt, encoding="utf-8")
            out.append(str(f))
        else:
            out.append(w.replace("{session}", session).replace("{folder}", str(folder)).replace("{prompt}", prompt[:24000]))   # Windows takes 32,000 letters at most
    return out, prompt if a.get("stdin") else ""


def turn_command(agent: str, size: str, system: str, prompt: str, folder: Path, name: str, web=False, files=False, code=False, plain=False, run="") -> tuple[list[str], str, str]:
    """One short turn of a team (teams.py) -> (command, stdin, model). No memory of earlier turns, no desk tools, none of your own settings: it knows only what it is told, which is
    what makes a blind test blind, and cheap. code: it may change files in `folder`, with the same rights as a job, and may start `run`, the team's own test. plain: without the model's name (the maker dropped it)."""
    a = AGENTS[agent]
    if not a.get("turn"):   # any other agent: its normal command, everything in one text
        cmd, stdin = command(agent, new_session(), folder, f"{system}\n\n{prompt}", name, False)
        return cmd, stdin, ""
    first, model = program(a["turn"][0]), "" if plain else a["sizes"].get(size, "")
    if not first:
        raise FileNotFoundError(f"{a['name']} is not on this computer. Install it: {a['get']}")
    out, own = list(first), "{system}" in a["turn"]
    for w in a["turn"][1:]:
        if w == "{model}":
            out += [x.replace("{}", model) for x in a["model"]] if model else []
            out += [x.replace("{}", {"small": "low", "medium": "medium", "big": "high"}[size]) for x in a["effort"]]
        elif w == "{system}":
            f = HOME / "jobs" / f"{name}.system.md"
            f.parent.mkdir(exist_ok=True)
            f.write_text(system, encoding="utf-8")
            out.append(str(f))
        else:
            out.append(w.replace("{folder}", str(folder)))
    tools = ",".join(x for x in (a.get("web", "") if web else "", a.get("files", "") if files else "") if x)
    if code:
        may = ",".join(x for x in (a.get("web", "") if web else "", f"Bash({run})" if run else "") if x)
        out += a["args"] + ([x.replace("{}", may) for x in a.get("may", [])] if may else [])
    else:   # {own}: Codex opens files on Windows only with the owner's own settings, so it gets those when it has files to open
        out += [w.replace("{tools}", tools).replace("{web}", "live" if web else "disabled").replace("{own}", "--ignore-user-config") for w in a["only"] if w != "{own}" or not files]
    return out + a.get("end", []), prompt if own else f"{system}\n\n{prompt}", model


def room(agent: str) -> dict:
    """How much of your plan is used -> {"now": [percent, when it starts over], "week": [...]}, or {} when it cannot be asked. Codex tells it for free; Claude says it with every answer (_claude)."""
    first = program("codex") if agent == "codex" else None
    if not first:
        return {}
    ask = "".join(json.dumps(x) + "\n" for x in ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "agent-desk", "version": "1"}}}, {"method": "initialized"},
                                                 {"id": 2, "method": "account/rateLimits/read"}))
    p = subprocess.Popen([*first, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace", env=clean(), **QUIET)
    stop = threading.Timer(20, p.kill)
    stop.start()
    try:
        p.stdin.write(ask)
        p.stdin.flush()
        for line in p.stdout:
            m = json.loads(line)
            if m.get("id") == 2:
                w = [x for x in ((m.get("result") or {}).get("rateLimits") or {}).values() if isinstance(x, dict) and "usedPercent" in x]
                return {"week" if x.get("windowDurationMins", 0) > 1440 else "now": [x["usedPercent"], x.get("resetsAt") or 0] for x in w}
    except (OSError, ValueError, TypeError):
        pass
    finally:
        stop.cancel()
        p.kill()
        p.wait()
    return {}


def new_session() -> str:
    return str(uuid.uuid4())


def _settings(f: Path, new: dict | None = None) -> dict:
    """Read an agent's own settings, or write them (what was there is kept next to it)."""
    if new is None:
        text = f.read_text(encoding="utf-8") if f.exists() else ""
        return json.loads(text) if text.strip() else {}
    if f.exists():
        shutil.copy2(f, f.with_name(f.name + ".before-desk"))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(new, indent=2), encoding="utf-8")
    return new


def join(agent: str) -> str:
    """Write the desk into the agent's own settings, so any chat with it can use the desk's tools."""
    a = AGENTS[agent]
    if a.get("join"):
        first = program(a["join"][0])
        if not first:
            raise ValueError(f"{a['name']} is not on this computer. Install it: {a['get']}")
        r = subprocess.run([*first, *a["join"][1:]], env=clean(), capture_output=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL, **QUIET)
        if r.returncode and "already exists" not in (r.stdout + r.stderr):
            raise ValueError((r.stderr or r.stdout).strip()[-300:])
    elif a.get("join_file"):
        at, block, more, top = a["join_file"]
        f = Path(at).expanduser()
        got = _settings(f)
        _settings(f, {**top, **got, block: {**(got.get(block) or {}), "desk": {"command": DESK[0], "args": [DESK[1], agent], **more}}})
        if a.get("may_file"):   # the desk's own tools and nothing else: nobody is there to press yes in a job
            f, rule = Path(a["may_file"][0]).expanduser(), a["may_file"][1]
            got = _settings(f)
            may = got.get("permissions") or {}
            if rule not in (may.get("allow") or []):
                _settings(f, {**got, "permissions": {**may, "allow": [*(may.get("allow") or []), rule]}})
    else:
        raise ValueError(f"Add this MCP server to {a['name']}: " + " ".join([*DESK, agent]))
    more = " This is for Muse Code on this computer. The Muse app lives in the cloud and needs the relay (README)." if agent == "muse" and not program("muse") else ""
    return f"{a['name']} has the desk now. Start a new chat with it and say: look at the desk.{more}"


# ---------------------------------------------------------------------------------------------------- where a job works
def _git(folder, *a) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(folder), *a], capture_output=True, encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL, **QUIET)


ORIGIN = {S["folders"][k] for k in S["origin"]}   # these follow GitHub


def head(folder) -> str:
    """The newest commit: of the folder, or of main on GitHub for a folder that follows it."""
    try:
        if folder in ORIGIN:
            _git(folder, "fetch", "-q", "origin")
        r = _git(folder, "rev-parse", "origin/HEAD" if folder in ORIGIN else "HEAD")
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def workdir(folder: Path, card: str, start: str = "") -> Path:
    """A git repo: the job gets its own copy (worktree) on its own branch, desk/<card>, so two agents never write over each other. Any other folder: that folder.
    start: the copy of the job this is a piece of, so it begins with what is there already."""
    folder.mkdir(parents=True, exist_ok=True)
    newest = head(folder)
    if not newest:
        if folder in ORIGIN:
            raise OSError(f"{folder} is not a clone with a main branch on GitHub.")
        return folder
    tree, branch = HOME / "trees" / card, f"desk/{card}"
    if not tree.exists():
        there = _git(folder, "rev-parse", "--verify", "-q", branch).returncode == 0
        add = ("-c", "checkout.workers=0", "worktree", "add")   # 0 = write the files on every core: 6 seconds became 1.7 for 9,000 files
        r = _git(folder, *add, str(tree), branch) if there else _git(folder, *add, "--no-track", "-b", branch, str(tree), f"desk/{Path(start).name}" if ours(start) else newest)
        if r.returncode:
            raise OSError("git could not make a copy to work in: " + r.stderr.strip()[-200:])
    return tree


def ours(where: str) -> bool:
    """Is it a copy we made, and still there?"""
    return bool(where) and Path(where).parent == HOME / "trees" and Path(where).exists()


def bring_home(where: str, piece: str) -> str:
    """Put a finished piece's work into the copy of the job that asked for it -> what went wrong, if anything."""
    if not ours(where) or not ours(piece) or where == piece:
        return ""
    branch = f"desk/{Path(piece).name}"
    r = _git(where, "-c", "user.name=Agent Desk", "-c", "user.email=desk@localhost", "merge", "-q", "--no-edit", "--no-verify", branch)
    if r.returncode:
        _git(where, "merge", "--abort")
        return f"The work on the branch {branch} does not fit with yours by itself. Its files are in {piece}: take over what is needed."
    return ""


def keep(where: str, title: str, push=True) -> None:
    """Commit what a turn changed to the job's own branch, so the next agent (and you) can read it. Only in a copy we made."""
    if not ours(where):
        return
    tree = Path(where)
    _git(tree, "add", "-A")
    if _git(tree, "diff", "--cached", "--quiet").returncode and _git(tree, "commit", "-q", "--no-verify", "-m", title).returncode:   # git does not know you yet
        _git(tree, "-c", "user.name=Agent Desk", "-c", "user.email=desk@localhost", "commit", "-q", "--no-verify", "-m", title)
    if push and ORIGIN and Path(_git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()).parent in ORIGIN and _git(tree, "rev-list", "-1", "origin/HEAD..HEAD").stdout.strip():
        _git(tree, "push", "-q", "origin", f"HEAD:refs/heads/desk/{tree.name}")


def put_away(where: str, branch_too=False) -> None:
    """The card was cleared: its copy goes (git refuses when something in it is not saved), its branch stays. branch_too: a team's idea that lost, so nothing of it is needed."""
    if ours(where):
        repo = Path(_git(where, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip())
        _git(repo, "worktree", "remove", *(["--force"] if branch_too else []), where)
        if branch_too:
            _git(repo, "branch", "-D", f"desk/{Path(where).name}")
