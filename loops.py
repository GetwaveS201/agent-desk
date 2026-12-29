"""Loops: "when this happens, do these steps, one agent after another". They stay on until you turn them off.

A loop is plain data (`set_loop` in server.py makes one):
    when     card_done: a job is finished (agents / words narrow it down) | commit: a folder has a new commit | every: each N minutes | asked: only when somebody starts it
    steps    [{"agent": "codex", "do": "Review it. ..."}, ...]  one after another; each gets what started the loop and what the steps before it said.
             agent "maker" is the agent that did the finished job: the step goes into its own thread
    rounds   a step may end its answer with NEXT: again (back to step 1), or NEXT: stop. This many rounds at most.

They can never run away: work a loop makes never starts a loop, a new loop waits for the owner's yes, and rounds, runs a day and jobs an hour all have a limit.
"""
import json
import re
import secrets
import time

import agents
from config import S

MOST_ROUNDS, MOST_A_DAY, MOST_STEPS = 10, 100, 12
NEXT = re.compile(r"^[ \t>*_`]*NEXT:[ \t*_`]*(again|stop)\b.*$", re.I | re.M)
WHEN = ("card_done", "commit", "every", "asked")


def now() -> float:
    return round(time.time(), 2)


def name_of(agent: str) -> str:
    return "Whoever did it" if agent == "maker" else agents.AGENTS[agent]["name"]


def check(s: dict, folders: dict) -> dict:
    """A loop someone asks for -> a clean one, or a reason in plain words."""
    name = " ".join(str(s.get("name") or "").split())[:60]
    if not name:
        raise ValueError("Give the loop a name.")
    when = s.get("when")
    if when not in WHEN:
        raise ValueError(f"when is one of: {', '.join(WHEN)}.")
    steps = [{"agent": str(x.get("agent") or "").lower(), "do": str(x.get("do") or "").strip()[:6000]} for x in s.get("steps") or [] if isinstance(x, dict)]
    if not 0 < len(steps) <= MOST_STEPS or not all(x["do"] for x in steps):
        raise ValueError(f"steps: 1 to {MOST_STEPS}, each with an agent and what to do.")
    for x in steps:
        if x["agent"] not in agents.AGENTS and not (x["agent"] == "maker" and when == "card_done"):
            raise ValueError(f"No agent \"{x['agent']}\" here. There is: {', '.join(agents.AGENTS)}" + (", maker." if when == "card_done" else ". maker works with card_done only."))
    who = [str(a).lower() for a in s.get("agents") or []]
    if set(who) - set(agents.AGENTS):
        raise ValueError(f"agents: only {', '.join(agents.AGENTS)}.")
    folder = str(s.get("folder") or "")
    if folder and folder not in folders or when == "commit" and not folder:
        raise ValueError(f"folder is one of: {', '.join(folders)}.")
    if when == "commit" and not agents.head(folders[folder]):
        raise ValueError(f"The folder {folder} is not a git repo with a commit in it.")

    def number(k, usual, least, most):
        try:
            return max(least, min(most, int(s.get(k) or usual)))
        except (TypeError, ValueError):
            raise ValueError(f"{k} is a number.") from None
    return {"name": name, "when": when, "agents": who, "words": " ".join(str(s.get("words") or "").lower().split())[:200], "folder": folder, "minutes": number("minutes", 60, 5, 10080),
            "steps": steps, "rounds": number("rounds", 3, 1, MOST_ROUNDS), "per_day": number("per_day", 20, 1, MOST_A_DAY)}


def plain(s: dict) -> str:
    """The loop in one plain line."""
    words = " or ".join(f"\"{w}\"" for w in s["words"].split())
    when = {"card_done": f"When {' or '.join(name_of(a) for a in s['agents']) or 'any agent'} finishes a job" + (f" about {words}" if words else ""),
            "commit": f"When something new lands on main in {s['folder']}" if s["folder"] in S["origin"] else f"When {s['folder']} has a new commit", "every": "Every " + next((f"{s['minutes'] // m} {n}s" if s["minutes"] > m else n for m, n in ((1440, "day"), (60, "hour")) if s["minutes"] % m == 0), f"{s['minutes']} minutes"), "asked": "When you start it"}[s["when"]]
    return when + ": " + ", then ".join(name_of(x["agent"]).replace("Whoever", "whoever") for x in s["steps"]) + "."


class Loops:
    """The part of the Desk that runs them (server.py mixes it in)."""

    def loops(self) -> list[dict]:
        return [{**json.loads(r["spec"]), "on": bool(r["on_"]), "made_by": r["made_by"], "last": r["last"], "note": r["note"], "plain": plain(json.loads(r["spec"]))}
                for r in self.q("select * from loops order by made")]

    def set_loop(self, who, spec):
        s = check(spec, self.folders)
        self.q("insert into loops(name,spec,on_,made_by,made,note,seen) values(?,?,0,?,?,'',?) on conflict(name) do update set spec=excluded.spec,on_=0,made_by=excluded.made_by,seen=excluded.seen",
               s["name"], json.dumps(s, ensure_ascii=False), who, now(), agents.head(self.folders[s["folder"]]) if s["when"] == "commit" else "")
        self.ask_loop(s, f"Turn on this loop? Yes | No\n{plain(s)} At most {s['per_day']} times a day, {s['rounds']} rounds each.\n" +
                      "\n".join(f"{i}. {name_of(x['agent'])}: {x['do']}" for i, x in enumerate(s["steps"], 1)))
        return s

    def ask_loop(self, s, note):
        """A loop goes on only by the owner's own press, on a card."""
        self.q("update cards set state='done', hidden=1 where gate='loop' and loop=? and state='approval'", s["name"])
        self.q("insert into cards(id,title,brief,by,state,note,gate,loop,created,updated) values(?,?,?,'Desk','approval',?,'loop',?,?,?)", secrets.token_hex(3), f"Loop: {s['name']}",
               plain(s), note, s["name"], now(), now())
        self.bump()
        self.write_board()

    def switch_loop(self, name, on):
        if not self.q("select 1 from loops where name=?", name):
            raise ValueError("No loop with that name.")
        s = next(x for x in self.loops() if x["name"] == name)
        self.q("update loops set on_=?, note='', last=case when ? then ? else last end, seen=case when ? then ? else seen end where name=?", int(on), s["when"] == "every" and on, now(),
               s["when"] == "commit" and on, agents.head(self.folders[s["folder"]]) if s["when"] == "commit" else "", name)
        self.q("update cards set state='done', hidden=1 where gate='loop' and loop=? and state='approval'", name)
        self.say("Desk", "news", f"Loop {'on' if on else 'off'}: {name}")

    def drop_loop(self, name):
        self.switch_loop(name, False)
        self.q("delete from loops where name=?", name)
        self.bump()

    # -------------------------------------------------------------------------------------------- starting one
    def start_loop(self, name, card=None, why="", where=""):
        """Run its steps once. `card` is the finished job that started it, `where` a commit's folder."""
        s = next((x for x in self.loops() if x["name"] == name), None)
        if not s:
            raise ValueError("No loop with that name.")
        day = self.q("select count(*) n from runs where loop=? and started>?", name, now() - 86400)[0]["n"]
        if day >= s["per_day"]:
            self.q("update loops set on_=0, note='Paused: it reached its limit for a day.' where name=?", name)
            self.ask_loop(s, f"This loop ran {day} times in a day and is paused. Turn it on again? Yes | No\n{plain(s)}")
            return None
        rid = secrets.token_hex(3)
        folder = s["folder"] or (card or {}).get("folder") or next(iter(self.folders))
        about = why or (f"{card['by_agent']} finished this job:\n{card['title']}\n\nWhat was asked:\n{card['brief'][:4000]}\n\nWhat {card['by_agent']} said:\n{self.result(card['id']) or card['note']}" if card else "")
        self.q("insert into runs(id,loop,spec,card,folder,dir,about,state,started) values(?,?,?,?,?,?,?,'running',?)", rid, name, json.dumps(s, ensure_ascii=False), (card or {}).get("id", ""), folder,
               where or (card or {}).get("dir") or "", about, now())
        self.q("update loops set last=? where name=?", now(), name)
        self.step(rid)
        return rid

    def step(self, rid):
        r = self.q("select * from runs where id=?", rid)[0]
        s, said, mine = json.loads(r["spec"]), json.loads(r["said"]), json.loads(r["cards"])
        n, x = r["step"], s["steps"][r["step"]]
        maker = x["agent"] == "maker"
        about = r["about"] + (f"\nIts own thread: {self.card(r['card'])['link']}" if r["card"] and self.card(r["card"])["link"] else "")
        text = "\n\n".join([
            f"You are step {n + 1} of {len(s['steps'])} in the loop \"{s['name']}\" (round {r['round']} of {s['rounds']} at most).", f"Do this:\n{x['do']}",
            *([f"What started it:\n{about}"] if about and not maker else []), *([f"What the steps before you said:\n" + "\n\n".join(f"{a}: {t[:6000]}" for a, t in said)] if said else []),
            "Work with what is really there (read the files, the diff, the link), not only with these words. End with your result in plain words, for the next step and for the owner. "
            f"If something still has to be fixed and checked again, make your last line NEXT: again (the steps after you run, then the loop starts over at step 1). If all is good and it should end here, NEXT: stop. Else it goes on by itself{'' if n + 1 < len(s['steps']) else ', and this is the last step'}."])
        old = r["card"] if maker else mine.get(str(n), "")
        if old:
            self.q("update runs set at=? where id=?", old, rid)
            self.tell_card("Desk", old, text, f"Loop {s['name']}, round {r['round']}")
            return
        start = self.card(r["card"])["title"] if r["card"] else time.strftime("%b %d, %H:%M")
        try:
            cid = self.start_work("Desk", f"{s['name']}: {start}", text, agent=x["agent"], folder=r["folder"], loop=s["name"], where=r["dir"], go=False)
        except ValueError as e:   # too many jobs this hour
            self.end_run(rid, "stopped", str(e))
            return
        self.q("update runs set at=?, cards=? where id=?", cid, json.dumps({**mine, str(n): cid}), rid)
        self.pump()

    def loop_heard(self, cid, result) -> bool:
        """A card finished. Was it a step of a loop? Then the loop goes on."""
        got = self.q("select * from runs where at=? and state='running'", cid)
        if not got:
            return False
        r = got[0]
        s, c = json.loads(r["spec"]), self.card(cid)
        way = (NEXT.findall(result) or [""])[-1].lower()
        said = json.loads(r["said"]) + [[agents.AGENTS[c["agent"]]["name"], NEXT.sub("", result).strip()]]
        self.q("update runs set said=?, dir=case when dir='' then ? else dir end, at='' where id=?", json.dumps(said[-8:], ensure_ascii=False), c["dir"], r["id"])
        mine, last = json.loads(r["cards"]), r["step"] + 1 >= len(s["steps"])
        again = way == "again" or mine.get("again", False)   # any step of this round asked for one more
        self.q("update runs set cards=? where id=?", json.dumps({**mine, "again": again and not last}), r["id"])
        if way == "stop" or last and not again:
            self.end_run(r["id"], "done", said[-1][1])
        elif last and r["round"] >= s["rounds"]:
            self.end_run(r["id"], "stopped", f"Stopped after {s['rounds']} rounds. {said[-1][1]}")
        else:
            self.q("update runs set step=?, round=round+? where id=?", 0 if last else r["step"] + 1, int(last), r["id"])
            self.step(r["id"])
        return True

    def end_run(self, rid, state, note):
        r = self.q("select * from runs where id=?", rid)[0]
        self.q("update runs set state=?, at='' where id=?", state, rid)
        note = " ".join(note.split())[:300]
        self.q("update loops set note=? where name=?", note, r["loop"])
        self.say("Desk", "news", f"Loop {'finished' if state == 'done' else 'stopped'}: {r['loop']}. {note}")

    # -------------------------------------------------------------------------------------------- what starts one
    def loops_after(self, c):
        """A whole job is finished: start every loop that waits for one like it. Work a loop made, or a piece another job handed out, never starts one."""
        if c["loop"] or c["parent"] or c["gate"]:
            return
        for s in self.loops():
            text = (c["title"] + " " + c["brief"]).lower()
            if s["on"] and s["when"] == "card_done" and (not s["agents"] or c["agent"] in s["agents"]) and (not s["words"] or any(re.search(r"\b" + re.escape(w), text) for w in s["words"].split())):
                self.start_loop(s["name"], {**c, "by_agent": agents.AGENTS[c["agent"]]["name"]})

    def loops_tick(self):
        """Every few seconds: the clock ones, and folders with a new commit."""
        for r in self.q("select * from loops where on_=1"):
            s = json.loads(r["spec"])
            if s["when"] == "every" and now() - (r["last"] or 0) >= s["minutes"] * 60 and not self.q("select 1 from runs where loop=? and state='running'", s["name"]):
                self.start_loop(s["name"], why="It is time again.")
            elif s["when"] == "commit" and now() - self.last_git.get(s["name"], 0) > (120 if self.folders[s["folder"]] in agents.ORIGIN else 20):
                self.last_git[s["name"]] = now()
                folder = self.folders[s["folder"]]
                head = agents.head(folder)
                if head and head != r["seen"]:
                    self.q("update loops set seen=? where name=?", head, s["name"])
                    new = agents._git(folder, "log", "--stat", "--no-color", "-n", "10", f"{r['seen']}..{head}" if r["seen"] else head).stdout
                    self.start_loop(s["name"], why=f"New commits in the folder {s['folder']} (now at {head[:10]}):\n{new[:6000]}")
