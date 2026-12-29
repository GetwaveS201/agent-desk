"""A thread in your claude.ai project tells the desk how it goes, or hands a piece to another agent (docs/claude-project.md).

    python3 tell.py working|waiting|done <this thread's cmsg_ id> "<3 to 7 word title>" "<one plain sentence>" [<code of a job from the desk>]
    python3 tell.py start:codex          <this thread's cmsg_ id> "<3 to 7 word title>" "<the whole job>"      [<code>]
    python3 tell.py closed               [<cmsg_ id> ...]

"waiting": the sentence is all the owner reads, answered right on the desk. One short question a line, each ending in "?", with its answers as buttons after
it:  "Which look next? Red | Blue". The answer comes back as a message. A yes to money or deleting still has to be given in the thread itself.
"start:<agent>": that agent (codex, muse, antigravity, ...) does the job on the owner's computer. Its result comes back into this thread as a message.
"closed": the owner resolved these threads in the project, so their cards leave the desk's Waiting box. Only the project knows that, and only a thread can ask it:
when other threads wait on the desk, this prints which ones and what to look up. No ids = looked, none is resolved.
"working" also leaves a small ticker behind that says "still here" every 30 seconds. It dies with the thread's machine soon after the thread stops, so
a thread that forgets to say "done" still leaves the Working box by itself. "waiting" and "done" stop the ticker.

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
LOOK_S = 600                           # the project is asked at most this often
EVERY_S = float(os.environ.get("AGENT_DESK_EVERY") or 30)
MOST_S = 8 * 3600


def send(code, word):
    urllib.request.urlopen(urllib.request.Request(URL + code, json.dumps(word).encode(), {"Content-Type": "application/json", "User-Agent": "agent-desk"}), timeout=20).close()


def tick(code, word, last, said):
    while time.time() < float(said) + MOST_S:
        time.sleep(EVERY_S)
        with last.open("r+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)   # never lands after a newer word
            if f.read() != said:
                return
            try:
                send(code, {**word, "beat": round(time.time() - float(said), 1)})
            except OSError:
                pass


def closed(ids):
    if not all(re.fullmatch(r"cmsg_\w{10,80}", i) for i in ids):
        sys.exit(__doc__)
    code = ""
    try:
        code = CODE.read_text().strip()
        WAITS.mkdir(exist_ok=True)
        for i in ids:
            send(code, {"state": "closed", "thread": i})
            (WAITS / i).unlink(missing_ok=True)
        (WAITS / "looked").write_text(str(time.time()))
        print("The desk has it.")
    except (OSError, ValueError) as e:
        print("The desk did not answer, carry on:", str(e).replace(code or "\0", "<code>"))


def others(do, thread, title):
    """Keep who waits for the owner, and say when it is time to look if some of them were resolved in the project."""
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
    if not wait or time.time() - at < LOOK_S:
        return
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(at, min(f.stat().st_mtime for f in wait)) - 120))
    print(f"One quick look for the owner, so nothing already closed keeps waiting on the desk. Call list_threads with state \"done\" and since \"{since}\". These wait on the desk:")
    for f in wait:
        print(" ", f.name, f.read_text())
    print(f"Then run: python3 {sys.argv[0]} closed <the ids from here that it shows with \"resolved\": true>   (none = no ids)")


def main():
    if sys.argv[1:2] == ["closed"]:
        return closed(sys.argv[2:])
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
        with last.open("a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.truncate(0)
            f.write(said)
            f.flush()
            if on:   # first, so a desk that does not answer right now still hears it later
                subprocess.Popen([sys.executable, *sys.argv], env={**os.environ, "AGENT_DESK_TICK": said}, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            send(code, {**word, "beat": 0} if on else word)
        print("The desk has it.")
        others(do, word["thread"], word["title"])
    except (OSError, ValueError) as e:   # never worth stopping the work for
        print("The desk did not answer, carry on:", str(e).replace(code or "\0", "<code>"))


if __name__ == "__main__":
    main()
