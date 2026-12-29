"""Teams: you give a goal, a group of agents works on it over and over until it is good, you stop it, or it used what you gave it.

One team, round after round:

    lead (once) -> scouts look -> makers each make one, all different -> a checker who never saw it made -> voters: new or best so far? blind, both ways around -> a coach learns -> again

What makes it get better and not just longer:
- Only a new one that beats the best takes its place, and nobody who judges knows which one is new, who made it, or what the goal's lead hoped for.
- When it can be measured (code), a real test on this computer decides, not an opinion.
- The team tests itself the same way: which agent, which maker, which kind of try and which way of working wins more often gets more turns, the rest still gets some.
- Your thumbs count more than every vote. A voter who disagrees with you counts less from then on.
- Every few rounds the best is held against the very first one, so a team that only fools its own voters is caught.
- Stuck: the scouts go out again and the makers have to leave the idea.

What keeps it from eating your plan: cheap models do most turns, every plan's real use is read (agents.room), the team rests when a plan is as full as settings.json "team" allows, and each
team has its own share. It never spends money. Every turn is kept, so after a restart it goes on where it was.
"""
import json
import random
import re
import secrets
import shlex
import shutil
import statistics
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path, PurePosixPath

import agents
import team_words as W
from config import HOME, OWNER, QUIET, S

BUDGETS = {"small": (3, 80), "normal": (10, 300), "big": (25, 900), "endless": (0, 0)}   # percent of a plan's week, and turns at most (for an agent that cannot tell its use)
PLACES = ("scout", "maker", "checker", "voter", "coach")
SIZES = ("small", "medium", "big")
MAKERS = 4          # new ones a round
STUCK = 2           # rounds without a new best before the scouts go out again
GIVE_UP = 8         # ... and before the team says: this is as good as I get it
LOOK_BACK = 4       # every so many rounds: is the best really better than the first one?
MOST_FILE, MOST_ALL = 40_000, 110_000    # letters of one file, and of all files, in one turn
TEXT = {".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".py", ".js", ".ts", ".html", ".css", ".srt", ".vtt", ".log", ".xml", ".toml", ".sql", ".sh", ".skill"}


REFUSED = re.compile(r"safeguard|usage policy|flagged (this|your|the) |violat\w+ .{0,40}polic|content.polic", re.I)
NO_MODEL = re.compile(r"model\b.{0,80}(not (found|exist|available|supported)|does ?n.t exist|unknown|invalid|no access|retired)|(unknown|invalid|unsupported) model|not supported.{0,60}model", re.I)


class Stopped(Exception):
    """The team was stopped or paused: leave quietly, every turn that ended is kept."""


class Trouble(Exception):
    """No agent could do a turn. The owner reads why."""


def now():
    return round(time.time(), 2)


def last_json(text):
    """The JSON object in an answer, whatever stands around it."""
    for m in re.finditer(r"\{", text):
        try:
            got, _ = json.JSONDecoder(strict=False).raw_decode(text[m.start():])
        except ValueError:
            continue
        if isinstance(got, dict) and got:
            return got
    raise ValueError("It did not answer with JSON.")


def result_of(text):
    """A maker's answer -> (idea, the result)."""
    m = re.search(r"^[ \t>*_#]*IDEA:[ \t*_]*(.*?)\s*^[ \t>*_#]*RESULT:[ \t*_]*\n?(.*)\Z", text, re.S | re.M)
    if not m or not m[2].strip():
        raise ValueError("It gave no RESULT.")
    body = m[2].strip()
    fence = re.fullmatch(r"```\w*\n(.*?)\n?```", body, re.S)
    return " ".join(m[1].split())[:300], fence[1] if fence else body


def alike(a, b):
    """0 to 1: how much of the wording two results share."""
    def bits(t):
        w = re.findall(r"\w+", t.lower())
        return {tuple(w[i:i + 4]) for i in range(max(1, len(w) - 3))}
    a, b = bits(a), bits(b)
    return len(a & b) / max(1, min(len(a), len(b)))


def read_file(name, raw):
    """A dropped file -> [(name, bytes to keep, text or None)]. A zipped skill opens up; a Word file gives its text; a picture or PDF is kept for agents that can open files."""
    clean = re.sub(r"[^\w .()-]", "_", PurePosixPath(name.replace("\\", "/")).name).strip(". ")[:80] or "file"
    kind = Path(clean).suffix.lower()
    if raw[:2] == b"PK":
        try:
            with zipfile.ZipFile(BytesIO(raw)) as z:
                if "word/document.xml" in z.namelist():
                    if z.getinfo("word/document.xml").file_size > 20_000_000:
                        raise ValueError("That document is too big.")
                    xml = z.read("word/document.xml").decode("utf-8", "replace")
                    text = re.sub(r"<[^>]+>", "", re.sub(r"</w:p>|<w:br/>", "\n", xml))
                    return [(clean, raw, text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&").strip())]
                inside = [i for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in TEXT and "__MACOSX" not in i.filename]
                inside.sort(key=lambda i: (Path(i.filename).name != "SKILL.md", len(i.filename)))
                if sum(i.file_size for i in inside[:40]) > 5_000_000:
                    raise ValueError("That zip is too big inside.")
                parts = [f"# {i.filename}\n{z.read(i).decode('utf-8', 'replace')}" for i in inside[:40]]
        except zipfile.BadZipFile:
            raise ValueError("That zip cannot be opened.") from None
        if not parts:
            raise ValueError("There is no text in that zip.")
        text = "\n\n".join(parts)
        return [(Path(clean).stem + ".md", text.encode(), text)]
    if kind in TEXT or b"\0" not in raw[:4000] and kind not in (".pdf",):
        return [(clean, raw, raw.decode("utf-8-sig", "replace"))]
    return [(clean, raw, None)]


class Teams:
    """The part of the Desk that runs them (server.py mixes it in)."""

    def teams_start(self):
        """Once, when the desk opens."""
        self.db.executescript("""
          create table if not exists teams(id text primary key, name text, goal text, state text, data text, by text, parent text default '', made real, updated real);
          create table if not exists tries(id integer primary key, team text, key text, round int, who text, agent text, model text, move text, way int default 0, dir text default '', idea text, text text,
            state text, marks text default '{}', why text default '', owner int default 0, said text default '', made real, unique(team, key));
          create table if not exists turns(id integer primary key, team text, key text, round int, place text, who text, agent text, model text, state text, say text default '', out text default '',
            tokens int default 0, started real, ended real default 0);
          create index if not exists turns_key on turns(team, key);""")
        self.q("update turns set state='lost' where state='working'")
        self.team_room = threading.Semaphore(S["team"]["at_once"])
        self.team_procs, self.team_threads, self.hold = {}, {}, False
        self.rooms = json.loads(self.kv("rooms") or "{}")
        for t in self.q("select id from teams where state in('on','rest')"):
            self.team_go(t["id"])

    # -------------------------------------------------------------------------------------------- the team's own page of facts
    def team(self, tid):
        r = self.q("select * from teams where id=?", tid)
        if not r:
            raise ValueError("No team with that id.")
        return {**json.loads(r[0]["data"]), **{k: r[0][k] for k in ("id", "name", "goal", "state", "by", "parent", "made")}}

    def team_change(self, tid, do=None, **kw):
        """Change its facts in one go: other threads (the owner's buttons) change them too."""
        with self.lock:
            r = self.q("select data, state, name from teams where id=?", tid)[0]
            d = json.loads(r["data"])
            state, name = kw.pop("state", r["state"]), kw.pop("name", r["name"])
            d.update(kw)
            if do:
                do(d)
            self.q("update teams set data=?, state=?, name=?, updated=? where id=?", json.dumps(d, ensure_ascii=False), state, name, now(), tid)
        self.bump()
        return self.team(tid)

    def tries(self, tid, where="1", *a):
        return [{**t, "marks": json.loads(t["marks"])} for t in self.q(f"select * from tries where team=? and {where} order by id", tid, *a)]

    def a_try(self, n):
        t = self.q("select * from tries where id=?", n)
        return {**t[0], "marks": json.loads(t[0]["marks"])} if t else None

    def mark(self, n, state=None, why=None, **marks):
        with self.lock:
            t = self.a_try(n)
            self.q("update tries set state=?, why=?, marks=? where id=?", state or t["state"], t["why"] if why is None else why[:600], json.dumps({**t["marks"], **marks}, ensure_ascii=False), n)
        self.bump()

    # -------------------------------------------------------------------------------------------- making one, and the owner's buttons
    def new_team(self, who, goal, folder="", budget="normal", parent=""):
        goal = str(goal or "").strip()[:20000]
        if len(goal) < 8:
            raise ValueError("Say what the team should solve.")
        if folder and folder not in self.folders:
            raise ValueError(f"No folder \"{folder}\" here. There is: {', '.join(self.folders)}.")
        if folder and not agents.head(self.folders[folder]):
            raise ValueError(f"The folder {folder} is not a git repo with a commit in it, so the makers cannot each get a copy.")
        if budget not in BUDGETS:
            raise ValueError(f"budget is one of: {', '.join(BUDGETS)}.")
        tid = secrets.token_hex(3)
        data = {"folder": folder, "budget": budget, "files": {}, "members": [], "round": 0, "phase": "", "best": 0, "first": 0, "winners": [], "lessons": [], "next": [], "notes": [], "said": "", "stuck": 0,
                "quiet": 0, "spent": {}, "seen": {}, "arms": {}, "ways": [{"id": 0, "text": ""}], "jobs": None, "changed": []}
        name = " ".join(goal.split())[:60]
        self.q("insert into teams(id,name,goal,state,data,by,parent,made,updated) values(?,?,?,'draft',?,?,?,?,?)", tid, name, goal, json.dumps(data), who, parent, now(), now())
        (HOME / "teams" / tid / "files").mkdir(parents=True, exist_ok=True)
        if who != OWNER:   # an agent may ask for a team; only the owner's own press starts one
            size = {"small": "a little", "normal": "a normal share", "big": "a lot", "endless": "as much as the limits allow, until you stop it"}[budget]
            self.team_card(tid, "approval", f"Start this team? Yes | No\n{who} asks for it. The goal: {goal[:900]}\nIt uses your plan: {size}." + (f" It may run its own tests in copies of {folder}." if folder else ""))
        self.bump()
        return tid

    def team_card(self, tid, state, note, **more):
        """The team as one card on the board, whatever it is doing."""
        t = self.team(tid)
        old = self.q("select id, state from cards where gate='team' and loop=?", tid)
        if not old:
            self.q("insert into cards(id,title,brief,by,state,note,gate,loop,agent,parent,created,updated) values(?,?,?,?,?,?,'team',?,'team',?,?,?)", secrets.token_hex(3), t["name"], t["goal"], t["by"], state,
                   note, tid, t["parent"], now(), now())
            self.write_board()
        else:
            self.set(old[0]["id"], state=state, note=note, title=t["name"], hidden=0, **more)
        self.bump()

    def team_file(self, tid, name, raw):
        if len(raw) > 15_000_000:
            raise ValueError("That file is too big. 15 MB at most.")
        t = self.team(tid)
        for n, keep, text in read_file(name, raw):
            at = HOME / "teams" / tid / "files"
            (at / n).write_bytes(keep)
            if text is not None and n != Path(n).stem + ".md":
                (at / (n + ".txt")).write_text(text, encoding="utf-8")
            skill = bool(re.match(r"\s*(# \S*SKILL\.md\s+)?---\s*\n.*?\b(name|description):", text or "", re.S))
            self.team_change(tid, lambda d: d["files"].update({n: {"skill": skill, "letters": len(text or ""), "text": text is not None, "for": [], "new": bool(t["members"])}}))

    def file_text(self, tid, name):
        at = HOME / "teams" / tid / "files"
        f = at / (name + ".txt")
        f = f if f.exists() else at / name
        return f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""

    def team_do(self, tid, what, body):
        """A button on the team's page."""
        t = self.team(tid)
        if what in ("start", "go"):
            if t["state"] not in ("draft", "paused", "ask", "done", "trouble"):
                return
            if what == "go" and body.get("more"):   # "keep going" past its share gives it the same share again
                self.team_change(tid, spent={}, turns0=self.turns_of(tid))
            self.team_change(tid, state="on", quiet=0, stuck=0, asked="", seen={}, winners=t["winners"][:-1] if t.get("asked") == "done?" else t["winners"])   # not happy = that one was not done
            self.team_card(tid, "working", "Putting the team together" if not t["members"] else "Going on", stuck=0)
            self.team_go(tid)
        elif what == "stop":
            if t["state"] in ("on", "rest"):
                self.team_stop(tid, "paused", "You stopped it.")
        elif what == "finish":
            self.team_finish(tid, "You said it is done.")
        elif what == "drop":
            self.team_stop(tid, "gone", "")
            self.q("delete from cards where gate='team' and loop=?", tid)
            for x in self.tries(tid):
                agents.put_away(x["dir"], branch_too=True)
            for table, col in (("tries", "team"), ("turns", "team"), ("teams", "id")):
                self.q(f"delete from {table} where {col}=?", tid)
            shutil.rmtree(HOME / "teams" / tid, ignore_errors=True)
            self.bump()
        elif what == "note":
            text = str(body.get("text") or "").strip()[:3000]
            if text:
                self.team_change(tid, lambda d: d["notes"].append(text))
        elif what == "verdict":
            self.verdict(tid, int(body["try"]), int(body.get("like") or 0), str(body.get("text") or "").strip()[:1000])
        elif what == "member":
            self.team_change(tid, lambda d: self.edit_member(d, body))
        elif what == "file":   # take one away
            def away(d):
                d["files"].pop(body["name"], None)
                for m in d["members"]:
                    m["files"] = [f for f in m["files"] if f != body["name"]]
            self.team_change(tid, away)
        else:
            raise ValueError("I do not know that one.")

    @staticmethod
    def edit_member(d, b):
        """The owner builds the team too: change one, add one, take one off."""
        m = next((x for x in d["members"] if x["id"] == b.get("id")), None)
        if b.get("off"):
            left = [x for x in d["members"] if x is not m]
            if m and m["place"] in ("maker", "checker", "voter", "coach") and not any(x["place"] == m["place"] for x in left):
                raise ValueError("The team needs at least one of these.")
            d["members"] = left
            return
        if not m:
            if b.get("place") not in PLACES or len(d["members"]) >= 20:
                raise ValueError("Pick what the new one does." if len(d["members"]) < 20 else "20 is the most.")
            m = {"id": f"m{max([int(x['id'][1:]) for x in d['members']] or [0]) + 1}", "place": b["place"], "name": "New one", "job": "", "size": "medium" if b["place"] in ("maker", "scout", "coach") else "small",
                 "agent": "", "files": []}
            d["members"].append(m)
        for k in ("name", "job"):
            if str(b.get(k) or "").strip():
                m[k] = str(b[k]).strip()[:60 if k == "name" else 3000]
        if b.get("size") in SIZES:
            m["size"] = b["size"]
        if "agent" in b:
            m["agent"] = b["agent"] if b["agent"] in agents.AGENTS else ""
        if isinstance(b.get("files"), list):
            m["files"] = [f for f in b["files"] if f in d["files"]]

    def verdict(self, tid, n, like, text):
        """The owner's own word on one result. It beats every vote: a best one they do not like is not the best any more."""
        x = self.a_try(n)
        if not x or x["team"] != tid:
            raise ValueError("That one is not there.")
        self.q("update tries set owner=?, said=? where id=?", max(-1, min(1, like)), text, n)
        t = self.team(tid)
        if like < 0 and t["best"] == n:
            self.mark(n, "disliked", "You did not like it.")
            back = [y for y in self.tries(tid, "state='was best' and owner>=0")]
            self.team_change(tid, best=back[-1]["id"] if back else 0, winners=[w for w in t["winners"] if w != n])
            if back:
                self.mark(back[-1]["id"], "best")
        elif like > 0 and t["best"] and t["best"] != n and self.a_try(t["best"])["owner"] <= 0:
            self.mark(t["best"], "was best")
            self.mark(n, "best", "You like this one.")
            self.team_change(tid, best=n)
        self.bump()

    def team_gate(self, c, yes):
        """The owner answered the team's card."""
        t = self.team(c["loop"])
        if t["state"] == "draft":
            return self.team_do(t["id"], "start", {}) if yes else self.team_do(t["id"], "drop", {})
        if t.get("asked") == "done?":
            return self.team_finish(t["id"], "You are happy with it.") if yes else self.team_do(t["id"], "go", {"more": True})
        return self.team_do(t["id"], "go", {"more": True}) if yes else self.team_finish(t["id"], "You left it here.")

    def team_stop(self, tid, state, note):
        self.team_change(tid, state=state)
        for p in [p for (team, _), p in list(self.team_procs.items()) if team == tid]:
            threading.Thread(target=self.kill, args=(p,), daemon=True).start()
        if note:
            self.team_card(tid, "done", note)

    def team_finish(self, tid, why):
        t = self.team(tid)
        self.team_stop(tid, "done", "")
        said = self.team_result(t)
        self.team_card(tid, "done", why + (" " + t["said"] if t["said"] else ""))
        c = self.q("select * from cards where gate='team' and loop=?", tid)[0]
        self.say("Team", "result", said, c["id"])
        self.say("Team", "news", f"Done: {t['name']}. {why}", c["id"])
        self.hand_back({**c, "dir": ""}, said)

    def team_result(self, t):
        """What the team hands over, also as a file."""
        got = [self.a_try(n) for n in dict.fromkeys([*t["winners"], *([t["best"]] if t["best"] else [])])]
        parts = [f"{x['idea']}\n\n{x['text']}" + (f"\n\nThe work is on the branch desk/{Path(x['dir']).name}." if x["dir"] else "") for x in got if x]
        said = ("\n\n---\n\n".join(parts) or "Nothing good enough yet.") + ("\n\nWhat the team learned:\n" + "\n".join("- " + x for x in t["lessons"]) if t["lessons"] else "")
        (HOME / "teams" / t["id"]).mkdir(parents=True, exist_ok=True)
        (HOME / "teams" / t["id"] / "result.md").write_text(f"# {t['name']}\n\n{said}\n", encoding="utf-8")
        for x in got:
            if x and x["dir"]:
                agents.keep(x["dir"], x["idea"])   # and to GitHub, for a folder that follows it
        return said

    # -------------------------------------------------------------------------------------------- who has room on their plan
    def heard_room(self, agent, room):
        with self.lock:
            self.rooms[agent] = {**room, "at": now()}
            self.kv("rooms", json.dumps(self.rooms))
            for r in self.q("select id, data from teams where state in('on','rest')"):   # how far the week moved while a team ran: other chats count too, so a team never takes more than its share
                d, week = json.loads(r["data"]), (room.get("week") or [None])[0]
                if week is not None:
                    was = d["seen"].get(agent, week)
                    d["spent"][agent] = round(d["spent"].get(agent, 0) + max(0, week - was), 1)
                    d["seen"][agent] = week
                    self.q("update teams set data=? where id=?", json.dumps(d, ensure_ascii=False), r["id"])

    def look_room(self, agent):
        """Ask an agent how full its plan is, once a minute at most."""
        if agent == "codex" and self.signed.get(agent) == "ready" and now() - self.rooms.get(agent, {}).get("at", 0) > 60:
            self.rooms.setdefault(agent, {})["at"] = now()   # one asks, the others go on
            got = agents.room(agent)
            if got:
                self.heard_room(agent, got)

    def full(self, agent):
        """Why this agent rests now, and until when -> (reason, time) or None."""
        r = self.rooms.get(agent) or {}
        for k, name in (("now", "5 hours"), ("week", "week")):
            used, until = (r.get(k) or [0, 0])[:2]
            if used >= S["team"][k] and (not until or until > now()):
                return f"{agents.AGENTS[agent]['name']} used {used:.0f}% of its {name}", until or now() + 1800
        return None

    def turns_of(self, tid):
        return self.q("select count(*) n from turns where team=?", tid)[0]["n"]

    def crew(self, t):
        """The agents this team may use right now."""
        share, _ = BUDGETS[t["budget"]]
        here = [a for a in agents.AGENTS if agents.runs_here(a) and self.signed.get(a) == "ready"]
        if not here:
            raise Trouble("No agent is ready. Connect Claude or Codex first.")
        left = [a for a in here if not share or t["spent"].get(a, 0) < share]
        return here, left, [a for a in left if not self.full(a)]

    def pick(self, t, m, seed, not_=()):   # not_: agents to leave out if there is another one
        """Who takes this turn. The owner's pick for this member first. Makers: whoever won more often gets more turns (a draw from what is known so far, so the others still get theirs).
        Voters: not all the same kind, one kind of eyes has one kind of blind spot. Others: whoever has the most room."""
        while True:
            self.awake(t["id"])
            t = self.team(t["id"])
            share, most = BUDGETS[t["budget"]]
            for a in agents.AGENTS:
                if agents.runs_here(a):
                    self.look_room(a)
            here, left, free = self.crew(t)
            if not left or most and self.turns_of(t["id"]) - t.get("turns0", 0) >= most and not any(self.rooms.get(a) for a in here):
                raise Trouble("share")
            if free:
                break
            why, until = min((self.full(a) for a in left), key=lambda x: x[1])
            with self.lock:
                self.awake(t["id"])
                self.team_change(t["id"], state="rest", rest=until, why=why)
                self.team_card(t["id"], "working", f"Resting. {why}, the rest is yours.")
            while self.team(t["id"])["state"] == "rest" and now() < until and all(self.full(a) for a in left):
                time.sleep(5)
                if self.hold:
                    raise Stopped
            if self.team(t["id"])["state"] == "rest":
                self.team_change(t["id"], state="on")
        free = [a for a in free if a not in not_] or free
        if m.get("agent") in free:
            return m["agent"]
        rnd = random.Random(seed)
        if m["place"] == "maker":
            slot, tried = int(re.findall(r"\d+", seed)[-1]), lambda a: sum(t["arms"].get(f"agent:{a}", [0, 0]))
            new = [a for a in free if tried(a) < MAKERS]
            if new:   # nobody knows yet who is good at this: take turns
                return new[slot % len(new)]
            if slot == MAKERS - 1:   # one place a round goes to whoever had the fewest: other heads, other ideas
                return min(free, key=tried)
            return max(free, key=lambda a: self.draw(t, f"agent:{a}", rnd))
        if m["place"] in ("voter", "scout"):
            return free[int(m["id"][1:]) % len(free)]
        if m["size"] != "small" and "claude" in free:   # the few turns everything hangs on
            return "claude"
        return min(free, key=lambda a: (self.rooms.get(a, {}).get("week") or [50])[0] + (0 if a in ("claude", "codex") else 30))

    @staticmethod
    def draw(t, arm, rnd):
        won, lost = t["arms"].get(arm, [0, 0])
        return rnd.betavariate(1 + won, 1 + lost)

    # -------------------------------------------------------------------------------------------- one turn of one agent
    def on(self, tid):
        t = self.q("select state from teams where id=?", tid)
        return bool(t) and t[0]["state"] in ("on", "rest") and not self.hold

    def awake(self, tid):
        if not self.on(tid):
            raise Stopped

    def turn(self, tid, key, m, words, read, extra="", web=False, code="", seed=None, round_=None, not_="", run=""):
        """One agent does one thing -> what `read` makes of its answer. A turn that was done before is not done again (key), so a restart loses nothing. Two more tries, with another agent if there is one."""
        done = self.q("select out from turns where team=? and key=? and state='done' order by id desc limit 1", tid, key)
        if done:
            return read(done[0]["out"])
        why, bad, plain = "", [not_] if not_ else [], False
        for attempt in range(2 if m["place"] == "scout" else 3):
            t = self.team(tid)
            a = self.pick(t, m, seed or f"{tid}{key}", bad)
            system, files = self.brief(t, m, code), any(not t["files"].get(f, {}).get("text", True) for f in m["files"])
            folder = Path(code) if code else HOME / "teams" / tid / "files"
            with self.team_room:
                self.awake(tid)
                name = f"team-{tid}-{secrets.token_hex(3)}"
                self.q("insert into turns(team,key,round,place,who,agent,model,state,started) values(?,?,?,?,?,?,?,'working',?)", tid, key, t["round"] if round_ is None else round_, m["place"], m["id"], a, "", now())
                n = self.q("select max(id) n from turns where team=? and key=?", tid, key)[0]["n"]
                self.bump()
                got, last = {"session": "", "say": "", "final": "", "done": None, "error": ""}, [0.0]

                def live():
                    if now() - last[0] > 0.7:
                        last[0] = now()
                        self.q("update turns set say=? where id=?", (got["say"] or got.get("doing") or "")[-4000:], n)
                        self.bump()
                try:
                    cmd, stdin, model = agents.turn_command(a, m["size"], system, words + (extra and "\n\n" + extra), folder, name, web=web, files=files or m["place"] == "lead" and bool(code), code=bool(code) and m["place"] in ("maker", "scout"), plain=plain, run=run)
                    self.q("update turns set model=? where id=?", model, n)
                    status, noise = self.team_run((tid, n), 1800 if code and m["place"] != "scout" else 600, cmd, stdin, folder, agents.AGENTS[a]["read"], got, live)
                    ok = got["done"] if got["done"] is not None else status == 0 and bool(got["final"].strip())
                    why = "" if ok else got["error"] or got["final"] or noise or f"it ended with code {status} and no words"
                except (OSError, subprocess.SubprocessError) as e:
                    why = str(e)
                finally:
                    for f in (HOME / "jobs").glob(name + "*"):
                        f.unlink(missing_ok=True)
                if got.get("room"):
                    self.heard_room(a, got["room"])
                if not why:
                    self.signed[a] = "ready"
                    try:
                        out = read(got["final"])
                        self.q("update turns set state='done', say='', out=?, tokens=?, ended=? where id=?", got["final"], got.get("tokens", 0), now(), n)
                        self.bump()
                        return out
                    except (ValueError, KeyError, TypeError, AttributeError) as e:
                        why = f"its answer could not be used ({e})"
                self.q("update turns set state=?, out=?, tokens=?, ended=? where id=?", "failed" if self.on(tid) else "lost", why[:2000], got.get("tokens", 0), now(), n)   # stopped by the owner is not a failure
                self.bump()
            self.awake(tid)
            if REFUSED.search(why):   # the agent's own safety rules said no: that is an answer, nobody else gets asked the same
                raise Trouble(f"{agents.AGENTS[a]['name']} would not do this one ({m['name']}): {' '.join(why.split())[:300]}")
            if self.signed_out(why):
                self.signed[a] = "signin"
            elif NO_MODEL.search(why) and not plain:
                plain = True   # the maker of the agent dropped that model: use the usual one
                continue
            bad.append(a)
            if attempt < 2:
                time.sleep(min(20, 2 ** attempt * 2) if re.search(r"overload|rate|busy|50\d|529|network|timed? ?out", why, re.I) else 0)
        raise Trouble(f"{m['name']}: {' '.join(why.split())[:300]}")

    def team_run(self, key, seconds, *a):
        try:
            return self.run(*a, seconds=seconds, started=lambda p: self.team_procs.update({key: p}))
        finally:
            self.team_procs.pop(key, None)

    def brief(self, t, m, code=""):
        """What this member always knows. The same words every time, so it is cheap."""
        if m["place"] == "lead":
            return W.LEAD + (W.LEAD_CODE if t["folder"] else "")
        blind = m["place"] == "checker"
        parts = [f"You are {m['name']}. {m['job']}" if blind else W.MEMBER.format(name=m["name"], job=m["job"], think=W.THINK if m["place"] in ("maker", "scout", "coach") else "",
                 goal=t["goal"], finish=t.get("finish", ""), who=t.get("who", ""), one=t.get("one", ""))]
        left = MOST_ALL
        for f in m["files"]:
            info = t["files"].get(f)
            if not info:
                continue
            if info["text"]:
                text = self.file_text(t["id"], f)[:min(MOST_FILE, left)]
                left -= len(text)
                parts.append(f"<{'skill' if info['skill'] else 'file'} name=\"{f}\">\n{text}\n</{'skill' if info['skill'] else 'file'}>\n" + ("Work the way this skill says." if info["skill"] else ""))
            else:
                parts.append(f"Open and use the file \"{f}\" in {HOME / 'teams' / t['id'] / 'files'}.")
        if t["notes"] and not blind:
            parts.append("The owner told the team:\n" + "\n".join("- " + x for x in t["notes"][-12:]))
        if not blind:
            said = [x for x in self.tries(t["id"], "owner<>0")][-10:]
            if said:
                parts.append("What the owner said about results so far. This counts more than anything else here:\n\n" + "\n\n".join(
                    f"{'LIKED' if x['owner'] > 0 else 'DID NOT LIKE'}{': ' + x['said'] if x['said'] else ''}\n<result>\n{x['text'][:2500]}\n</result>" for x in said))
        return "\n\n".join(p for p in parts if p.strip())

    def all_of(self, jobs):
        """Turns side by side -> their results in order; one that failed is None. All failed = trouble."""
        if not jobs:
            return []
        out, wrong = [None] * len(jobs), []

        def one(i, f):
            try:
                out[i] = f()
            except (Trouble, Stopped) as e:
                wrong.append(e)
        with ThreadPoolExecutor(len(jobs)) as pool:
            for i, f in enumerate(jobs):
                pool.submit(one, i, f)
        stop = next((e for e in wrong if isinstance(e, Stopped) or str(e) == "share"), None)
        if stop or len(wrong) == len(jobs):
            raise stop or wrong[0]
        return out

    # -------------------------------------------------------------------------------------------- the rounds
    def team_go(self, tid):
        with self.lock:
            old = self.team_threads.get(tid)

            def run():
                if old and old.is_alive():
                    old.join()
                self.team_live(tid)
            self.team_threads[tid] = threading.Thread(target=run, daemon=True)
            self.team_threads[tid].start()

    def team_live(self, tid):
        try:
            if not self.team(tid)["members"]:
                self.plan(tid)
            while True:
                self.awake(tid)
                self.route(tid)
                if self.team_round(tid):
                    return
        except Stopped:
            return
        except Trouble as e:
            t = self.team(tid)
            if str(e) == "share":
                self.ask_owner(tid, "more?", f"The team used its share of your plan. Give it the same again? Yes | No\n{t['said']}")
            else:
                self.trouble(tid, str(e))
        except Exception as e:   # noqa: BLE001  a bug must show up on the card, not in a thread nobody sees
            self.trouble(tid, f"Something broke: {type(e).__name__}: {e}")

    def ask_owner(self, tid, asked, note):
        self.team_result(self.team(tid))
        with self.lock:   # state and card in one go, and not when the owner stopped it just now
            if self.on(tid):
                self.team_card(tid, "approval", note)
                self.team_change(tid, state="ask", asked=asked, phase="")

    def trouble(self, tid, why):
        with self.lock:
            if self.on(tid):
                self.team_card(tid, "working", why, stuck=1)
                self.team_change(tid, state="trouble")

    def phase(self, tid, phase, note):
        with self.lock:   # else a team that was stopped just now would look like it works
            self.awake(tid)
            self.team_change(tid, phase=phase)
            self.team_card(tid, "working", note)

    def plan(self, tid):
        """The lead reads the goal and the files and puts the team together."""
        t = self.team(tid)
        self.phase(tid, "plan", "Putting the team together")
        folder = str(self.folders[t["folder"]]) if t["folder"] else ""
        left, parts = MOST_ALL, [f"The goal, in the owner's words:\n{t['goal']}"]
        for f, info in t["files"].items():
            text = self.file_text(tid, f)[:min(MOST_FILE, left)] if info["text"] else "(a picture or PDF: give it to whoever needs to see it)"
            left -= len(text)
            parts.append(f"<file name=\"{f}\"{' kind=\"skill\"' if info['skill'] else ''}>\n{text}\n</file>")
        lead = {"id": "lead", "place": "lead", "name": "Lead", "job": "", "size": "big", "agent": "", "files": []}
        extra = ""
        for go in range(3):
            p = self.turn(tid, f"plan/{go}", lead, "\n\n".join(parts), lambda x: self.clean_plan(last_json(x), t), extra, code=folder, round_=0)
            if not p["test"]:
                break
            base = str(agents.workdir(self.folders[t["folder"]], f"{tid}-0"))
            number, why = self.measure(tid, p["test"], base)
            if not why:
                p["base"] = {"dir": base, "number": number}
                break
            extra = f"You wrote this test before:\n{json.dumps(p['test'])}\nIt does not work here: {why}\nGive the whole JSON again with a test that works, or with \"test\": null."
            if go == 2:
                p["test"] = None
        self.team_change(tid, **p)
        if p["start"]:
            n = self.add_try(tid, "start", 0, {"id": "", "agent": "", "model": "", "move": "today", "way": 0}, "Today's version", p["start"])
            self.check_try(tid, 0, n)
            self.mark(n, "best", "What the team has to beat.")
            self.team_change(tid, best=n, first=n)

    @staticmethod
    def clean_plan(p, t):
        asks = [{"ask": str(x["ask"])[:400], "must": bool(x.get("must"))} for x in p["asks"] if isinstance(x, dict) and x.get("ask")][:10]
        members = []
        for m in p["members"]:
            if m.get("place") in PLACES and len(members) < 16:
                members.append({"id": f"m{len(members) + 1}", "place": m["place"], "name": str(m.get("name") or m["place"]).strip()[:40], "job": str(m.get("job") or "")[:3000],
                                "size": m["size"] if m.get("size") in SIZES else "small", "agent": "", "files": [f for f in m.get("files") or [] if f in t["files"]]})
        for place, least in (("maker", 2), ("checker", 1), ("voter", 1), ("coach", 1)):
            if sum(m["place"] == place for m in members) < least:
                raise ValueError(f"it needs {least} {place}")
        if len(asks) < 2:
            raise ValueError("it needs asks")
        test = p.get("test") if t["folder"] and isinstance(p.get("test"), dict) and p["test"].get("code") and p["test"].get("run") else None
        if test:
            name = Path(str(test.get("file") or "team_test.py")).name
            target = test.get("target")
            test = {"what": str(test.get("what") or "")[:200], "file": name, "code": str(test["code"]), "run": str(test["run"])[:300], "better": "higher" if test.get("better") == "higher" else "lower",
                    "target": float(target) if isinstance(target, (int, float)) else None}
        try:
            want = max(1, min(10, int(p.get("want") or 1)))
        except (TypeError, ValueError):
            want = 1
        return {"name": str(p.get("name") or t["name"])[:60], "finish": str(p["finish"])[:1000], "one": str(p["one"])[:3000], "who": str(p.get("who") or "")[:1000], "asks": asks, "test": test,
                "start": "" if t["folder"] else str(p.get("start") or "").strip()[:60000], "want": want, "members": members}

    def route(self, tid):
        """Files dropped in later: a cheap turn says who needs them."""
        t = self.team(tid)
        new = [f for f, i in t["files"].items() if i["new"]]
        if not new:
            return
        who = "\n".join(f"- {m['name']} ({m['place']}): {m['job']}" for m in t["members"])
        words = f"The goal: {t['goal'][:3000]}\n\nThe team:\n{who}\n\nThe new files:\n" + "\n\n".join(f"{f}:\n{self.file_text(tid, f)[:3000]}" for f in new) + "\n\n" + W.FILES
        got = self.turn(tid, f"files/{len(t['files'])}/{'-'.join(new)[:80]}", {"id": "lead", "place": "coach", "name": "Lead", "job": "", "size": "small", "agent": "", "files": []}, words, last_json)

        def give(d):
            for f in new:
                names = got.get(f) if isinstance(got.get(f), list) else []
                d["files"][f]["new"] = False
                for m in d["members"]:
                    if (m["name"] in names or not names and m["place"] == "maker") and f not in m["files"]:
                        m["files"].append(f)
        self.team_change(tid, give)

    def add_try(self, tid, key, round_, job, idea, text, dir_="", state="made"):
        self.q("insert or ignore into tries(team,key,round,who,agent,model,move,way,dir,idea,text,state,made) values(?,?,?,?,?,?,?,?,?,?,?,?,?)", tid, key, round_, job["id"], job["agent"], job["model"], job["move"],
               job["way"], dir_, idea, text[:200_000], state, now())
        self.bump()
        return self.q("select id from tries where team=? and key=?", tid, key)[0]["id"]

    def cast(self, t):
        """This round's makers: who, which kind of try, which way of working. What won more often comes up more often; every round has at least one that improves and one from nothing."""
        rnd = random.Random(f"{t['id']}-{t['round']}")
        makers = [m for m in t["members"] if m["place"] == "maker"]
        order = sorted(makers, key=lambda m: -self.draw(t, f"who:{m['id']}", rnd))
        good = len([x for x in self.tries(t["id"], "state in('best','was best','close')")])
        if not t["best"]:
            moves = ["fresh"] * MAKERS
        elif t["stuck"] >= STUCK:
            moves = ["fresh", "wild", "fresh", "wild"]
        else:
            rest = sorted(["better", "fresh", "wild", *(["mix"] if good > 1 else [])], key=lambda k: -self.draw(t, f"move:{k}", rnd))
            moves = ["better", "fresh", *rest[:2]]
        ways = t["ways"][-2:]
        return [{"slot": i, "who": order[i % len(order)]["id"], "move": moves[i], "way": ways[i % len(ways)]["id"], "hint": t["next"][i] if i < len(t["next"]) else ""} for i in range(MAKERS)]

    def team_round(self, tid):
        """One whole round -> True when the team stops here."""
        t = self.team(tid)
        if t["jobs"] is None:
            t = self.team_change(tid, lambda d: d.update(round=d["round"] + 1))
            r = t["round"]
            scouts = [m for m in t["members"] if m["place"] == "scout"]
            if scouts and (r == 1 or t["stuck"] and t["stuck"] % STUCK == 0):
                self.phase(tid, "look", f"Round {r}. Looking around")
                again = W.SCOUT_AGAIN + f"\nFound before:\n{t.get('notebook', '')[-6000:]}\n\nTried:\n{self.tried(t)}\n" if r > 1 else ""
                got = self.all_of([lambda m=m: self.look(tid, r, m, again) for m in scouts])
                notes = "\n\n".join(f"{m['name']} found:\n{x}" for m, x in zip(scouts, got) if x)
                t = self.team_change(tid, notebook=((t.get("notebook", "")[-6000:] + "\n\n") if r > 1 else "") + notes)
            t = self.team_change(tid, jobs=self.cast(t))
        r, jobs = t["round"], t["jobs"]
        # make
        self.phase(tid, "make", f"Round {r}. {len(jobs)} agents are each making one")
        made = [n for n in self.all_of([lambda j=j: self.make(tid, r, j) for j in jobs]) if n]
        # check
        self.phase(tid, "check", f"Round {r}. Checking what came out")
        self.all_of([lambda n=n: self.check_try(tid, r, n) for n in made])
        # vote: the strongest two that passed, one after the other, against the best so far
        self.phase(tid, "vote", f"Round {r}. Holding the good ones against the best")
        good = sorted([x for x in map(self.a_try, made) if x["state"] in ("checked", "best", "close", "lost", "was best")], key=lambda x: (self.number_rank(t, x), -x["marks"].get("yes", 0)))
        for x in good[2:]:
            if x["state"] == "checked":
                self.mark(x["id"], "lost", "Two others from this round were stronger.")
        for x in good[:2]:
            if x["state"] == "checked":
                self.face(tid, r, x["id"])
        # learn
        self.phase(tid, "learn", f"Round {r}. Learning from it")
        return self.team_learn(tid, r, made)

    def tried(self, t, most=30):
        got = self.tries(t["id"])[-most:]
        return "\n".join(f"- {x['idea']} [{x['state']}{'. ' + x['why'] if x['why'] else ''}]" for x in got) or "nothing yet"

    def look(self, tid, r, m, again):
        """One scout goes looking: on the web, and for code also in a copy of the folder, where it may try things."""
        t, code = self.team(tid), ""
        if t["folder"]:
            best = self.a_try(t["best"])
            code = str(agents.workdir(self.folders[t["folder"]], f"{tid}-{r}-{m['id']}", best["dir"] if best else ""))
        try:
            return self.turn(tid, f"r{r}/look/{m['id']}", m, W.SCOUT.replace("{again}", again), lambda x: x.strip()[:8000], web=True, code=code, **self.with_test(t, code))
        finally:
            if code:
                agents.put_away(code, branch_too=True)

    @staticmethod
    def with_test(t, code):
        """The team's own test, laid in a copy so its agent can see its number while it works."""
        if not code or not t.get("test"):
            return {}
        (Path(code) / t["test"]["file"]).write_text(t["test"]["code"], encoding="utf-8")
        return {"run": t["test"]["run"]}

    def make(self, tid, r, j):
        """One maker makes one."""
        t = self.team(tid)
        m = next((x for x in t["members"] if x["id"] == j["who"]), None) or next(x for x in t["members"] if x["place"] == "maker")
        best, folder = self.a_try(t["best"]), ""
        key = f"r{r}/make/{j['slot']}"
        move = j["move"] if best else "fresh"
        parts = [W.MAKE[move]]
        if t["winners"]:
            parts.append("These are already done and good. Yours has to be a different idea from all of them:\n" + "\n".join("- " + self.a_try(n)["idea"] for n in t["winners"]))
        if move in ("better", "mix"):
            parts.append(f"The best so far{' (' + self.reads(t, best) + ')' if best['marks'] else ''}:\n<best>\n{best['text']}\n</best>")
        if move == "mix":
            other = [x for x in self.tries(tid, "state in('close','was best') and owner>=0 and id<>?", best["id"])]
            if other:
                other = random.Random(f"{tid}{key}").choice(other[-5:])
                parts.append(f"Another strong one:\n<other>\n{other['text']}\n</other>")
        parts.append(f"Tried so far, with what came of it:\n{self.tried(t)}")
        if t["lessons"]:
            parts.append("What the team learned:\n" + "\n".join("- " + x for x in t["lessons"]))
        if t.get("notebook"):
            parts.append("What the scouts found:\n" + t["notebook"][-9000:])
        way = next((w["text"] for w in t["ways"] if w["id"] == j["way"]), "")
        parts += [f"Work this way: {way}"] if way else []
        parts += [f"The coach's idea for you: {j['hint']}"] if j["hint"] else []
        if t["folder"]:
            start = best["dir"] if best and best["dir"] and move in ("better", "mix") else ""
            folder = str(agents.workdir(self.folders[t["folder"]], f"{tid}-{r}-{j['slot']}", start))
            parts.append(W.MAKE_CODE.format(test=f"What counts is what `{t['test']['run']}` says: run it before and after. Do not touch {t['test']['file']}." if t["test"] else "Do not touch the tests."))
        else:
            parts.append(W.MAKE_ANSWER)
        idea, text = self.turn(tid, key, m, "\n\n".join(parts), result_of, code=folder, **self.with_test(t, folder))
        got = self.q("select agent, model from turns where team=? and key=? and state='done' order by id desc limit 1", tid, key)[0]
        if folder:
            if t["test"] and agents._git(folder, "ls-files", "--error-unmatch", t["test"]["file"]).returncode:
                (Path(folder) / t["test"]["file"]).unlink(missing_ok=True)
            agents.keep(folder, idea, push=False)
            diff = agents._git(folder, "diff", "--no-color", agents._git(folder, "merge-base", "HEAD", agents.head(self.folders[t["folder"]]) or "HEAD").stdout.strip() or "HEAD~1", "HEAD").stdout
            text += f"\n\nThe change:\n{diff[:60000]}" if diff.strip() else ""
        n = self.add_try(tid, key, r, {**j, **got, "id": m["id"], "move": move}, idea, text, folder)
        x = self.a_try(n)
        if x["state"] == "made":
            if folder and "The change:" not in text:
                self.mark(n, "dropped", "It changed nothing.")
            same = next((y for y in self.tries(tid, "id<?", n) if alike(text, y["text"]) > (0.97 if move == "better" else 0.8)), None) if not folder else None
            if same:
                self.mark(n, "dropped", f"Almost word for word an older one: {same['idea']}")
        return n

    def reads(self, t, x):
        """A result's marks in a few words."""
        m, out = x["marks"], []
        if m.get("number") is not None and t.get("test"):
            out.append(f"{t['test']['what']}: {m['number']:g}")
        if m.get("weakest"):
            out.append("a stranger's weakest point: " + m["weakest"])
        return ". ".join(out)

    def check_try(self, tid, r, n):
        """The real test, if there is one; then fresh eyes answer the questions."""
        t, x = self.team(tid), self.a_try(n)
        if x["state"] != "made":
            return
        if t.get("test") and x["dir"]:
            number, why = self.measure(tid, t["test"], x["dir"])
            if why:
                return self.mark(n, "dropped", f"The test failed: {why}")
            self.mark(n, number=number)
        m = random.Random(f"{tid}{n}").choice([m for m in t["members"] if m["place"] == "checker"])
        ran = f"This was tried for real just now, on this computer: `{t['test']['run']}` ran to its end and passed. {t['test']['what']}: {number:g}.\n\n" if t.get("test") and x["dir"] else ""
        if x["dir"]:
            ran += W.CHECK_CODE
        words = f"<result>\n{x['text']}\n</result>\n\n{ran}" + W.CHECK.format(asks="\n".join(f"{i}. {a['ask']}" for i, a in enumerate(t["asks"], 1)))

        def read(out):
            got = last_json(out)
            yes = {int(a["n"]): a for a in got["answers"]}
            return {"tell": str(got.get("tell") or "")[:600], "weakest": str(got.get("weakest") or "")[:400], "fix": str(got.get("fix") or "")[:400],
                    "asks": [{"yes": None if x["dir"] and yes[i].get("yes") is None else yes[i].get("yes") is True, "why": str(yes[i].get("why") or "")[:300]} for i in range(1, len(t["asks"]) + 1)]}
        def missed(got):
            return [a["ask"] for a, g in zip(t["asks"], got["asks"]) if a["must"] and g["yes"] is False]
        got = self.turn(tid, f"r{r}/check/{n}", m, words, read, not_=x["agent"])   # by another agent than the one who made it
        no = missed(got)
        if no:   # one pair of eyes can miss something: throwing it away takes two
            by = self.q("select agent from turns where team=? and key=? and state='done' order by id desc limit 1", tid, f"r{r}/check/{n}")[0]["agent"]
            again = self.turn(tid, f"r{r}/check/{n}/2", m, words, read, not_=by)
            still = [a for a in no if a in missed(again)]
            no, got = still, got if still else again
        self.mark(n, "dropped" if no else "checked", f"It missed a must: {no[0]}" if no else "", yes=sum(g["yes"] is True for g in got["asks"]), of=sum(g["yes"] is not None for g in got["asks"]), **got)

    @staticmethod
    def number_rank(t, x):
        n = x["marks"].get("number")
        return 0 if n is None or not t.get("test") else n if t["test"]["better"] == "lower" else -n

    def measure(self, tid, test, folder):
        """Run the team's own test in a copy -> (number, "") or (None, what went wrong). "none" as a score is allowed for today's version only: then everything that works beats it."""
        (Path(folder) / test["file"]).write_text(test["code"], encoding="utf-8")   # fresh every time: a maker cannot change what it is measured with
        cmd = shlex.split(test["run"])
        cmd = [sys.executable.replace("pythonw", "python") if cmd[0] in ("python", "python3", "py") else shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
        got = {"out": ""}
        try:
            with self.team_room:
                self.awake(tid)
                code, noise = self.team_run((tid, f"test-{secrets.token_hex(2)}"), 180, cmd, "", folder, lambda line, g: g.update(out=(g["out"] + line)[-8000:]), got)
        except OSError as e:
            return None, str(e)
        finally:
            tracked = agents._git(folder, "ls-files", "--error-unmatch", test["file"]).returncode == 0
            if not tracked:
                (Path(folder) / test["file"]).unlink(missing_ok=True)
        self.awake(tid)
        said = re.findall(r"^SCORE:\s*(-?[\d.]+(?:e-?\d+)?|none)\s*$", got["out"], re.M | re.I)
        if not said or code:
            return None, " ".join((noise or got["out"] or f"it ended with code {code}").split())[-400:]
        if said[-1].lower() == "none":
            return (None, "the outcome is not right any more") if not folder.endswith("-0") else (None, "")
        return float(said[-1]), ""

    # -------------------------------------------------------------------------------------------- new or best so far
    def votes(self, tid, key, new, old, size="small"):
        """Every voter sees both, twice, the other way around the second time. Only one who picks the same one both times has an opinion -> (share for the new one, share for the old one, what they said)."""
        t = self.team(tid)
        voters = [m for m in t["members"] if m["place"] == "voter"]
        jobs = []
        for m in voters:
            for flip in (0, 1):
                a, b = (old, new) if flip else (new, old)
                words = f"<A>\n{a['text']}\n</A>\n\n<B>\n{b['text']}\n</B>\n\n" + (W.VOTE_CODE if t["folder"] else W.VOTE)

                def read(out, flip=flip):
                    got = last_json(out)
                    pick = str(got["pick"]).strip().upper()[:1]
                    if pick not in ("A", "B", "S"):
                        raise ValueError("no pick")
                    return {"new": 0 if pick == "S" else 1 if (pick == "A") != bool(flip) else -1, "why": str(got.get("why") or "")[:300]}
                jobs.append(lambda m=m, words=words, read=read, flip=flip: self.turn(tid, f"{key}/{m['id']}/{flip}", {**m, "size": size if size != "small" else m["size"]}, words, read, seed=f"{tid}{key}{m['id']}"))
        got, yes, no, said = self.all_of(jobs), 0.0, 0.0, []
        for i, m in enumerate(voters):
            two = [g for g in got[2 * i:2 * i + 2] if g]
            pick = two[0]["new"] if len(two) == 2 and two[0]["new"] == two[1]["new"] else 0
            heavy = self.trust(tid, m["id"])[0]
            yes, no = yes + heavy * (pick > 0), no + heavy * (pick < 0)
            said.append({"who": m["id"], "pick": pick, "why": two[0]["why"] if two else ""})
        all_ = sum(self.trust(tid, m["id"])[0] for m in voters)
        return yes / all_, no / all_, said

    def trust(self, tid, who):
        """How much a voter counts: as often as they agreed with the owner's own thumbs -> (weight, right, of)."""
        right = of = 0
        for x in self.tries(tid, "owner<>0"):
            for v in x["marks"].get("votes") or []:
                if v["who"] == who and v["pick"]:
                    of, right = of + 1, right + (v["pick"] == x["owner"])
        return (1 + right) / (2 + of) * 2, right, of

    def face(self, tid, r, n):
        """A new one against the best so far."""
        t, x = self.team(tid), self.a_try(n)
        best = self.a_try(t["best"])
        if not best:
            won, why = True, "The first one that passed."
            if t.get("test") and x["marks"].get("number") is not None and (t.get("base") or {}).get("number") is not None and not self.beats(t["test"], x["marks"]["number"], t["base"]["number"]):
                won, why = False, f"Not better than today: {x['marks']['number']:g} against {t['base']['number']:g}."
        elif t.get("test") and None not in (x["marks"].get("number"), best["marks"].get("number")):   # measured: no votes needed
            won = self.beats(t["test"], x["marks"]["number"], best["marks"]["number"])
            why = f"{x['marks']['number']:g} against {best['marks']['number']:g}."
        else:
            yes, no, said = self.votes(tid, f"r{r}/vote/{n}", x, best)
            won = yes > 0.5 or yes > no and yes >= 0.34 and x["marks"].get("yes", 0) > best["marks"].get("yes", 0)
            why = next((v["why"] for v in said if v["pick"] == (1 if won else -1)), "Nobody could tell it from the best one.")
            self.mark(n, votes=said, share=[round(yes, 2), round(no, 2)])
            if not won and yes >= no and yes > 0:
                return self.mark(n, "close", why)
        if not won:
            return self.mark(n, "lost", why)
        if best:
            self.mark(best["id"], "was best")
        self.mark(n, "best", why)
        self.team_change(tid, best=n, first=t["first"] or n, changed=[*t["changed"], {"round": r, "try": n}][-200:])

    @staticmethod
    def beats(test, new, old):
        """Better by more than a test shakes by itself."""
        return new < old * 0.98 if test["better"] == "lower" else new > old * 1.02

    # -------------------------------------------------------------------------------------------- learning, and is it done
    def points(self, x):
        """What a try earned for who and what made it."""
        return 1.0 if x["owner"] > 0 or x["state"] in ("best", "was best") else 0.0 if x["owner"] < 0 or x["state"] == "dropped" else 0.6 if x["state"] == "close" else 0.25

    def team_learn(self, tid, r, made):
        t = self.team(tid)
        best, moved = self.a_try(t["best"]), any(c["round"] == r for c in t["changed"])
        coach = next(m for m in t["members"] if m["place"] == "coach")
        makers = {m["id"]: m["name"] for m in t["members"]}
        rows = []
        for x in map(self.a_try, made):
            k = x["marks"]
            rows.append(f"<try by=\"{makers.get(x['who'], x['who'])}\" kind=\"{x['move']}\" outcome=\"{x['state']}\">\nIDEA: {x['idea']}\n{x['text'][:5000]}\n\nOutcome: {x['why']}\n" + (f"Measured: {k['number']:g}\n" if k.get("number") is not None else "") +
                        (f"A stranger says it is: {k['tell']}\nWeakest: {k['weakest']}\nNo to: {'; '.join(a['ask'] for a, g in zip(t['asks'], k['asks']) if not g['yes']) or 'nothing'}\n" if k.get("asks") else "") +
                        "".join(f"{makers.get(v['who'], '')} {'wanted this one' if v['pick'] > 0 else 'wanted the old best' if v['pick'] < 0 else 'saw no difference'}: {v['why']}\n" for v in k.get("votes") or []) + "</try>")
        back = t.get("back")
        words = "\n\n".join([f"Round {r}. " + ("There is a new best." if moved else f"No new best for {t['stuck'] + 1} rounds."), "This round:\n" + "\n\n".join(rows),
                             *([f"The best now:\n<best>\n{best['text'][:8000]}\n</best>\n{self.reads(t, best)}"] if best else []), f"Everything tried:\n{self.tried(t, 40)}",
                             "Lessons so far:\n" + ("\n".join("- " + x for x in t["lessons"]) or "none"),
                             *([f"Held against the very first one, the best one of round {back['round']} was wanted by {back['yes']:.0%} and not wanted by {back['no']:.0%}. If that is not clearly more, the votes went for something that is not better. Say what."] if back else []),
                             W.COACH.replace("{n}", str(MAKERS))])

        def read(out):
            got = last_json(out)
            return {"lessons": [str(x)[:400] for x in got["lessons"]][:8], "next": [str(x)[:800] for x in got.get("next") or []][:MAKERS], "way": str(got.get("way") or "").strip()[:1000], "said": " ".join(str(got.get("said") or "").split())[:300],
                    "done": got.get("done") is True}
        got = self.turn(tid, f"r{r}/learn", coach, words, read)
        missing, quiet = [], 0 if moved else t["quiet"] + 1
        hit = bool(best and t.get("test") and t["test"]["target"] is not None and best["marks"].get("number") is not None
                   and (best["marks"]["number"] <= t["test"]["target"] if t["test"]["better"] == "lower" else best["marks"]["number"] >= t["test"]["target"]))
        good = best and best["owner"] >= 0 and best["marks"].get("yes", 0) >= best["marks"].get("of", 1)
        finished = False
        if best and best["id"] not in t["winners"] and best["marks"] and (hit or got["done"] and good or good and quiet >= STUCK):
            self.phase(tid, "final", f"Round {r}. A last look before you see it")
            final = self.turn(tid, f"r{r}/final", {"id": "lead", "place": "coach", "name": "Last look", "job": "", "size": "big", "agent": "", "files": [f for f in t["files"] if len(t["files"]) < 6]},
                              f"<result>\n{best['text']}\n</result>\n{self.reads(t, best) if hit else ''}\n\n{W.FINAL}", last_json)
            finished = final.get("done") is True
            missing = [str(x)[:400] for x in final.get("missing") or []][:3] if not finished else []
        if r % LOOK_BACK == 0 and best and t["first"] and t["first"] != best["id"] and not hit:   # are we fooling ourselves?
            yes, no, _ = self.votes(tid, f"r{r}/back", best, self.a_try(t["first"]), "medium")
            back = {"round": r, "yes": yes, "no": no}

        def store(d):
            for x in map(self.a_try, made):
                p = self.points(x)
                for arm in (f"agent:{x['agent']}", f"who:{x['who']}", f"move:{x['move']}", f"way:{x['way']}"):
                    a = d["arms"].setdefault(arm, [0, 0])
                    a[0], a[1] = round(a[0] + p, 2), round(a[1] + 1 - p, 2)
            d.update(lessons=got["lessons"], next=[*(f"The last look says this is missing: {x}" for x in missing), *got["next"]][:MAKERS], said=got["said"], stuck=0 if moved or missing else d["stuck"] + 1, quiet=quiet, jobs=None,
                     back=back)
            self.ways(d, got["way"])
            if finished:
                d["winners"].append(best["id"])
                if len(d["winners"]) < d["want"]:   # the next one starts from nothing, and has to be another idea
                    d.update(best=0, stuck=0, quiet=0)
        t = self.team_change(tid, store)
        for x in map(self.a_try, made):   # a copy that lost is not needed any more
            if x["dir"] and x["state"] in ("lost", "dropped"):
                agents.put_away(x["dir"], branch_too=True)
        if finished and len(t["winners"]) >= t["want"]:
            self.ask_owner(tid, "done?", f"The team thinks it is done. Are you happy with it? Yes | No, keep going\n{got['said']}")
            return True
        if quiet >= GIVE_UP and t["budget"] != "endless":
            self.ask_owner(tid, "more?", f"{GIVE_UP} rounds without anything better. Keep going? Yes | No\n{got['said']}")
            return True
        return False

    @staticmethod
    def ways(d, new):
        """The team's way of working, tested like everything else: today's against one new one, half the makers each. After 6 tries each the worse one goes."""
        if len(d["ways"]) == 2:
            a, b = d["ways"]
            (wa, la), (wb, lb) = (d["arms"].get(f"way:{w['id']}", [0, 0]) for w in (a, b))
            if min(wa + la, wb + lb) < 6:
                return
            d["ways"] = [b if wb / (wb + lb) > wa / (wa + la) else a]
        if new and all(alike(new, w["text"]) < 0.7 for w in d["ways"]):
            last = max([w["id"] for w in d["ways"]] + [int(k[4:]) for k in d["arms"] if k.startswith("way:")])
            d["ways"].append({"id": last + 1, "text": new})

    # -------------------------------------------------------------------------------------------- what the page shows
    def teams_short(self):
        out = []
        for r in self.q("select id, name, state, data, updated from teams where state<>'gone' order by updated desc"):
            d = json.loads(r["data"])
            out.append({"id": r["id"], "name": r["name"], "state": r["state"], "round": d["round"], "best": d["best"]})
        return out

    def team_face(self, tid):
        """Everything the team's page needs."""
        t = self.team(tid)
        r = t["round"]
        turns = self.q("select id, key, round, place, who, agent, model, state, substr(say,-600) say, started, ended, tokens from turns where team=? and round>=? and state<>'lost' order by id", tid, r if t["jobs"] is not None or t["phase"] in ("look", "plan") else max(0, r))
        tries = [{**{k: x[k] for k in ("id", "round", "who", "agent", "model", "move", "way", "idea", "state", "why", "owner", "said", "made")}, "yes": x["marks"].get("yes"), "of": x["marks"].get("of"),
                  "number": x["marks"].get("number")} for x in self.tries(tid)]
        best = self.a_try(t["best"])
        used = self.q("select agent, model, count(*) n, sum(tokens) tokens from turns where team=? group by agent, model order by n desc", tid)
        share = BUDGETS[t["budget"]][0]
        return {**{k: t.get(k) for k in ("id", "name", "goal", "state", "folder", "budget", "files", "members", "round", "phase", "finish", "one", "who", "asks", "winners", "want", "lessons", "said", "stuck", "notes", "ways",
                                         "arms", "back", "rest", "why", "asked", "spent", "made")}, "test": {k: t["test"][k] for k in ("what", "better", "target", "run")} if t.get("test") else None, "base": (t.get("base") or {}).get("number"),
                "turns": turns, "tries": tries, "best": best, "used": used, "share": share, "rooms": self.rooms, "limits": {k: S["team"][k] for k in ("now", "week")},
                "trust": {m["id"]: self.trust(tid, m["id"])[1:] for m in t["members"] if m["place"] == "voter"},
                "all": self.q("select count(*) n, coalesce(sum(tokens),0) tokens, coalesce(sum(ended-started),0) seconds from turns where team=? and ended>0", tid)[0]}
