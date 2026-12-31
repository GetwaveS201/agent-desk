"""A thread in your claude.ai project tells the desk how it goes, or hands a piece to another agent (docs/claude-project.md).

    python3 tell.py working|waiting|done <this thread's cmsg_ id> "<3 to 7 word title>" "<one plain sentence>" [<code of a job from the desk>]
    python3 tell.py start:codex          <this thread's cmsg_ id> "<3 to 7 word title>" "<the whole job>"      [<code>]
    python3 tell.py seen                 [<cmsg_ id> "<title>" ...] [closed <cmsg_ id> ...]

"waiting": the sentence is all the owner reads, answered right on the desk. One short question a line, each ending in "?", with its answers as buttons after
it:  "Which look next? Red | Blue". The answer comes back as a message. A yes to money or deleting still has to be given in the thread itself.
"start:<agent>": that agent (codex, muse, antigravity, ...) does the job on the owner's computer. Its result comes back into this thread as a message.
"seen": the other threads that work right now, so one that forgot to say so shows on the desk too. "closed": the owner resolved these in the project, so their cards
leave the desk's Waiting box. Only the project knows both, and only a thread can ask it: every few minutes this prints what to look up.
"working" also leaves a small ticker behind that says "still here" every 30 seconds. It dies with the thread's machine soon after the thread stops, so
a thread that forgets to say "done" still leaves the Working box by itself. "waiting" and "done" stop the ticker.
A thread that goes on and forgets to say "working" shows up all the same: a small git hook in its own cloud copy of the repo (never on the owner's computer, never over
a hook that is there) sees it use git and says so. And a word the desk missed (that computer slept) is said again by whichever thread works next.

It needs your relay's address ("door") and the path of the file with the project's code ("claude_project": {"code_file"}). It reads them from settings.json next to it,
or from AGENT_DESK_STATUS (https://.../desk-status/) and AGENT_DESK_CODE. The code itself never goes into a repo.
"""
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

_FILE = Path(__file__).resolve().parent / "settings.json"
S = json.loads(_FILE.read_text(encoding="utf-8")) if _FILE.exists() else {}
URL = os.environ.get("AGENT_DESK_STATUS") or S.get("door", "") + "-status/"
CODE = Path(os.environ.get("AGENT_DESK_CODE") or S.get("claude_project", {}).get("code_file", "desk.code"))
WAITS = CODE.parent / "desk-waiting"   # one small file for each thread that waits for the owner, seen by every thread of the project
LOOK_S = 180                           # the project is asked at most this often
RETELL_S, KEEP_S = 300, 24 * 3600      # words the desk may have missed are said again this often, for this long
GIT = Path(tempfile.gettempdir()) / "agent-desk-git"   # touched when the thread uses git
IDLE_S = 600                           # no git for this long: a thread that only git gave away has stopped
SETTLE_S = float(os.environ.get("AGENT_DESK_SETTLE") or 60)   # git right after "waiting" or "done" is only tidying up
EVERY_S = float(os.environ.get("AGENT_DESK_EVERY") or 30)
MOST_S = 8 * 3600


def send(code, word):
    urllib.request.urlopen(urllib.request.Request(URL + code, json.dumps(word).encode(), {"Content-Type": "application/json", "User-Agent": "agent-desk"}), timeout=20).close()


def tick(code, word, last, said):
    alive, start = last.with_suffix(".tick"), time.time()
    while time.time() < start + MOST_S or GIT.exists() and time.time() - GIT.stat().st_mtime < 3600:   # a long day goes on as long as git is used
        alive.touch()
        time.sleep(EVERY_S)
        if os.environ.get("AGENT_DESK_BY_GIT") and time.time() - GIT.stat().st_mtime > IDLE_S:
            return
        with last.open("r+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)   # never lands after a newer word
            if f.read() != said:
                return
            try:
                send(code, {**word, "beat": round(time.time() - float(said), 1), "at": float(said), "sent": time.time()})
            except OSError:
                pass
        retell(word["thread"])


def ticker(argv, said, **env):
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), *argv], env={**os.environ, "AGENT_DESK_TICK": said, **env}, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def retell(thread):
    """Say the last "waiting" and "done" of the other threads again: the desk's computer may have slept through them. The desk knows by "at" which ones it had."""
    mark = WAITS / "retold"
    try:
        if not CODE.exists() or mark.exists() and time.time() - mark.stat().st_mtime < RETELL_S:
            return
        WAITS.mkdir(exist_ok=True)
        mark.touch()
        for f in WAITS.glob("word-*.json"):
            word = json.loads(f.read_text())
            if time.time() - word["at"] > KEEP_S:
                f.unlink(missing_ok=True)
            elif word["thread"] != thread and word["state"] != "working":
                send(CODE.read_text().strip(), word)
    except (OSError, ValueError, KeyError):
        pass


def hook():
    """The git hook that gives away a thread that works and did not say so. Only in a cloud thread's own copy of the repo."""
    git = lambda *a: subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), *a], capture_output=True, text=True).stdout.strip()   # noqa: E731
    if not os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or git("config", "core.hooksPath"):
        return
    at = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    f = Path(at) / "hooks" / "reference-transaction"
    if not at or f.exists():
        return
    f.parent.mkdir(exist_ok=True)
    f.write_text(f"""#!/bin/sh
# Agent Desk (tell.py): this thread uses git, so it works. At most once a minute, and it never holds git up.
[ "$1" = committed ] || exit 0
[ -n "$(find '{GIT}' -mmin -1 2>/dev/null)" ] && exit 0
: > '{GIT}'
'{sys.executable}' '{Path(__file__).resolve()}' again </dev/null >/dev/null 2>&1 &
exit 0
""")
    f.chmod(0o755)


def again():
    """The hook saw this thread use git. If its ticker is gone, or its last word was "waiting" or "done" a while ago, it works and the desk does not know."""
    mine = sorted(GIT.parent.glob("agent-desk-*.word"), key=lambda f: f.stat().st_mtime)
    if not mine:
        return
    argv, said = json.loads(mine[-1].read_text())
    alive = mine[-1].with_suffix(".tick")
    if alive.exists() and time.time() - alive.stat().st_mtime < EVERY_S * 2.5 + 20 or argv[0] != "working" and time.time() - float(said) < SETTLE_S:
        return
    if argv[0] == "done":   # new work after its last reply
        argv = ["working", argv[1], argv[2], "It works on this again.", *argv[4:]]
        os.execve(sys.executable, [sys.executable, str(Path(__file__).resolve()), *argv], {**os.environ, "AGENT_DESK_BY_GIT": "1"})
    ticker(argv, said, **({} if argv[0] == "working" else {"AGENT_DESK_BY_GIT": "1"}))   # a question stays a question, and it works too


def looked(args):
    cut = args.index("closed") if "closed" in args else len(args)
    on, ids = [list(p) for p in zip(args[1:cut:2], args[2:cut:2])], args[cut + 1:]
    if args[:1] == ["seen"] and cut % 2 == 0 or not all(re.fullmatch(r"cmsg_\w{10,80}", i) for i in [*ids, *(p[0] for p in on)]):
        sys.exit(__doc__)
    code = ""
    try:
        code = CODE.read_text().strip()
        WAITS.mkdir(exist_ok=True)
        if args[0] == "seen":
            send(code, {"state": "seen", "thread": "seen", "threads": on, "sent": time.time()})
        for i in ids:
            send(code, {"state": "closed", "thread": i})
            (WAITS / i).unlink(missing_ok=True)
            (WAITS / f"word-{i}.json").unlink(missing_ok=True)
        (WAITS / "looked").write_text(str(time.time()))
        print("The desk has it.")
    except (OSError, ValueError) as e:
        print("The desk did not answer, carry on:", str(e).replace(code or "\0", "<code>"))


def others(do, thread, title):
    """Keep who waits for the owner, and say when it is time to look in the project: who works, and who of those that wait was resolved."""
    if not CODE.exists():
        return
    WAITS.mkdir(exist_ok=True)
    mine = WAITS / Path(thread).name
    if do == "waiting":
        mine.write_text(title)
    else:
        mine.unlink(missing_ok=True)
    looked = WAITS / "looked"
    at = float(looked.read_text()) if looked.exists() else 0
    wait = [f for f in WAITS.glob("cmsg_*") if f != mine]
    if time.time() - at < LOOK_S:
        return
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(min([time.time() - 3600, *(max(at, f.stat().st_mtime) for f in wait)]) - 120))
    print(f"One quick look for the owner, so the desk shows every thread that works and nothing already closed. Call list_threads with limit 40 and since \"{since}\". Then run:")
    print(f"python3 {sys.argv[0]} seen <id> \"<title>\" <id> \"<title>\" ...   every other thread it shows with state \"working\" (none = nothing after seen)")
    if wait:
        print("and in the same line, at the end: closed <id> ...   those of these that it shows with \"resolved\": true (none = leave closed out)")
    for f in wait:
        print(" ", f.name, f.read_text())


def main():
    if sys.argv[1:2] in (["seen"], ["closed"]):
        return looked(sys.argv[1:])
    if sys.argv[1:] == ["again"]:
        return again()
    do, _, agent = (sys.argv[1] if len(sys.argv) > 1 else "").partition(":")
    if len(sys.argv) not in (5, 6) or do not in ("working", "waiting", "done", "start") or (do == "start") != bool(agent):
        sys.exit(__doc__)
    word = dict(zip(("thread", "title", "note"), sys.argv[2:5]))
    word |= {"start": agent} if agent else {"state": do}
    word["session"] = os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID", "")   # where an answer goes
    last = Path(tempfile.gettempdir()) / f"agent-desk-{Path(word['thread']).name}"
    code = ""
    try:
        code = sys.argv[5] if len(sys.argv) == 6 else CODE.read_text().strip()
        if os.environ.get("AGENT_DESK_TICK"):
            return tick(code, word, last, os.environ["AGENT_DESK_TICK"])
        if agent:
            send(code, word)
            return print(f"The desk has it. {agent.capitalize()}'s result comes back into this thread as a message.")
        said, on = str(time.time()), do == "working"
        word["at"] = float(said)
        with last.open("a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.truncate(0)
            f.write(said)
            f.flush()
            if on:   # first, so a desk that does not answer right now still hears it later
                ticker(sys.argv[1:], said)
            last.with_suffix(".tick").unlink(missing_ok=True)
            mine = last.with_suffix(".word")
            mine.touch(0o600)
            mine.write_text(json.dumps([sys.argv[1:], said]))
            if CODE.exists():
                WAITS.mkdir(exist_ok=True)
                (WAITS / f"word-{Path(word['thread']).name}.json").write_text(json.dumps(word))
            hook()
            send(code, {**word, "beat": 0} if on else word)
        print("The desk has it.")
        if not on:
            print("When you go on with this, even if the answer came here and not from the desk, first run it again with: working")
        others(do, word["thread"], word["title"])
        retell(word["thread"])
    except (OSError, ValueError) as e:   # never worth stopping the work for
        print("The desk did not answer, carry on:", str(e).replace(code or "\0", "<code>"))


if __name__ == "__main__":
    main()
