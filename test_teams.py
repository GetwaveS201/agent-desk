"""pytest test_teams.py: a whole team with stand-in agents. A result here is a text with "worth <number>" in it: the voters want the higher number, the makers get better at it. No AI."""
import io
import json
import os
import re
import subprocess
import sys
import time
import zipfile


def answer(text, me):
    """What a stand-in says on a team's turn. FAKE_TEAM (json) bends it."""
    bend = json.loads(os.environ.get("FAKE_TEAM", "{}"))
    time.sleep(bend.get("slow", 0))
    worth = [float(x) for x in re.findall(r"worth (-?[\d.]+)", text)]
    if "You put together a small team" in text:
        if bend.get("lead") == "bad":
            return "no idea"
        return "Here: " + json.dumps({
            "name": "Best number", "finish": "The number is high.", "one": "one text with a number", "who": "Kim, on the bus", "want": bend.get("want", 1), "start": bend.get("start", ""),
            "asks": [{"ask": "Has it a number?", "must": True}, {"ask": "Is it over 50?", "must": False}], "test": bend.get("test"),
            "members": [{"place": "scout", "name": "Scout", "job": "Look.", "size": "medium", "files": []},
                        *({"place": "maker", "name": f"Maker {x}", "job": f"Think like {x}.", "size": "medium", "files": ["how.md"]} for x in ("a cook", "a clown", "a miner", "a pilot")),
                        {"place": "checker", "name": "Eyes", "job": "Look at it cold.", "size": "small"},
                        *({"place": "voter", "name": f"Voter {x}", "job": f"You are {x}.", "size": "small"} for x in ("Ann", "Bo", "Cy")),
                        {"place": "coach", "name": "Coach", "job": "Teach.", "size": "medium"}]})
    if "You are the one who looks" in text:
        return "Numbers that work are high."
    if "IDEA: the idea in one plain sentence" in text:
        if bend.get("maker_fails") == me:
            raise SystemExit(1)
        if bend.get("refuse"):
            raise SystemExit("API Error: this model's safeguards flagged this message")
        if bend.get("test"):   # code: make it faster
            n = float(open("speed.txt").read())
            open("speed.txt", "w").write(str(n * 0.6))
            return "IDEA: skip work\nRESULT:\nIt skips work now."
        best = re.search(r"<best>.*?worth ([\d.]+)", text, re.S)
        new = (float(best[1]) if best else 10) + (len(text) % 7) + bend.get("step", 6)
        if bend.get("flat"):
            new = 10
        words = " ".join(f"w{hash((text, i)) % 9999}" for i in range(30))
        return f"IDEA: go to {new}\nRESULT:\nworth {new} {words}"
    if "You see a result for the first time" in text:
        return json.dumps({"tell": "a number", "answers": [{"n": 1, "why": "there", "yes": me != "codex" if bend.get("must_once") else bend.get("must", True)}, {"n": 2, "why": "", "yes": bool(worth and worth[0] > 50)}], "weakest": "too low", "fix": "higher"})
    if "you get to keep one of two" in text or "Two different changes" in text:
        a, b = (float(re.search(rf"<{x}>.*?worth ([\d.]+)", text, re.S)[1]) for x in "AB")
        if bend.get("always_a"):
            return '{"felt": "x", "pick": "A", "why": "it was first"}'
        return json.dumps({"felt": "x", "pick": "same" if a == b else "A" if a > b else "B", "why": "the higher one"})
    if "You are the coach" in text:
        return json.dumps({"lessons": ["Go higher."], "next": ["add 1", "add 2", "add 3", "add 4"], "way": f"Count {'aloud quietly slowly backwards'.split()[len(text) % 4]} first, then write it {len(text)} times.", "said": "Higher is better.",
                           "done": bool(worth and max(worth) > 50)})
    if "You have the last look" in text:
        if bend.get("test"):
            return '{"done": true, "missing": [], "why": "ok"}'
        worth = [float(re.search(r"worth ([\d.]+)", text.split("<result>")[-1])[1])]
        return json.dumps({"done": worth[0] > 50, "missing": [] if worth[0] > 50 else ["more"], "why": "ok"})
    if "Files were added" in text:
        return json.dumps({"late.md": ["Voter Ann"]})
    raise SystemExit("what is this? " + text[:300])


if "pytest" in sys.modules:
    import pytest

    from test_desk import PORT, good, make, named, post, until, use  # noqa: F401

    @pytest.fixture
    def desk(make):
        return make(without=("muse", "antigravity"), team={"at_once": 12})

    def team(d, tid, *states, s=40):
        states = states or ("ask",)
        return until(lambda: (lambda t: t["state"] in (*states, "trouble") and t)(d.team(tid)), s)

    def start(d, goal="Find the best number there is", bend=None, monkeypatch=None, **k):
        if bend is not None:
            monkeypatch.setenv("FAKE_TEAM", json.dumps(bend))
        tid = d.new_team(d.module.OWNER, goal, **k)
        d.team_do(tid, "start", {})
        return tid

    def card(d, tid):
        return d.q("select * from cards where gate='team' and loop=?", tid)[0]

    def test_a_team_gets_better_until_it_is_done(desk):
        d = desk
        d.new = start(d)
        t = team(d, d.new)
        assert t["asked"] == "done?", d.q("select * from turns where state='failed'")
        tries = d.tries(d.new)
        best = d.a_try(t["best"])
        worth = lambda x: float(re.search(r"worth ([\d.]+)", x["text"])[1])   # noqa: E731
        assert worth(best) == max(worth(x) for x in tries if "stronger" not in x["why"]) > 50 and t["winners"] == [best["id"]]
        steps = [worth(d.a_try(c["try"])) for c in t["changed"]]
        assert steps == sorted(steps) and len(steps) > 2   # every new best beat the one before
        assert {x["move"] for x in tries} >= {"fresh", "better"} and {x["agent"] for x in tries} == {"claude", "codex"}
        assert t["lessons"] == ["Go higher."] and any(k.startswith("agent:") for k in t["arms"])
        c = card(d, d.new)
        assert c["state"] == "approval" and d.questions(c, owner=True)[0]["picks"] == ["Yes", "No, keep going"]
        assert not d.questions(c)[0]["picks"] or d.questions(c)[0]["own"]   # no agent can say yes for the owner
        d.answer(c["id"], {"0": "Yes"})
        assert d.team(d.new)["state"] == "done" and card(d, d.new)["state"] == "done" and "worth" in d.result(c["id"])
        assert (d.module.HOME / "teams" / d.new / "result.md").read_text().count("worth") == 1
        assert not list((d.module.HOME / "jobs").glob("team-*"))

    def test_the_judges_are_blind(desk):
        d = desk
        tid = start(d)
        team(d, tid)
        asked = [x for x in d.log() if "you get to keep one of two" in x["prompt"]]
        assert asked
        for x in asked:
            for leak in ("best so far", "IDEA:", "claude", "codex", "Round", "new one"):
                assert leak not in x["prompt"].split("<A>")[1], leak
        for x in d.log():
            if "You see a result for the first time" in x["prompt"]:
                assert "Find the best number" not in x["prompt"]   # it does not know what it should find
        flips = {k["key"][-1] for k in d.q("select key from turns where key like '%/vote/%'")}
        assert flips == {"0", "1"}

    def test_a_no_from_the_agents_own_safety_rules_is_an_answer(desk, monkeypatch):
        """Nobody else is asked the same thing, and the owner reads why."""
        d = desk
        tid = start(d, bend={"refuse": True}, monkeypatch=monkeypatch)
        t = team(d, tid)
        assert t["state"] == "trouble" and "would not do this one" in card(d, tid)["note"]
        assert {x["n"] for x in d.q("select count(*) n from turns where team=? and place='maker' group by key", tid)} == {1}

    def test_throwing_one_away_takes_two(desk, monkeypatch):
        d = desk
        tid = start(d, bend={"must_once": True}, monkeypatch=monkeypatch)
        until(lambda: d.team(tid)["round"] >= 2, 40)
        d.team_do(tid, "stop", {})
        assert not [x for x in d.tries(tid) if x["why"].startswith("It missed a must")]
        two = d.q("select a.agent one, b.agent two from turns a join turns b on b.team=a.team and b.key=a.key||'/2' where a.key like '%/check/%'")
        assert two and all(x["one"] != x["two"] for x in two)

    def test_a_voter_who_always_takes_the_first_one_has_no_say(desk, monkeypatch):
        d = desk
        tid = start(d, bend={"always_a": True}, monkeypatch=monkeypatch)
        until(lambda: d.team(tid)["round"] >= 3, 40)
        d.team_do(tid, "stop", {})
        assert len(d.team(tid)["changed"]) == 1   # only the very first one got in

    def test_stop_and_go_on_where_it_was(desk):
        d = desk
        tid = start(d)
        until(lambda: d.team(tid)["round"] >= 2, 30)
        d.team_do(tid, "stop", {})
        until(lambda: not d.team_procs and not d.team_threads[tid].is_alive())
        n = d.turns_of(tid)
        time.sleep(0.6)
        assert d.turns_of(tid) == n and card(d, tid)["state"] == "done"
        d.team_do(tid, "go", {})
        team(d, tid)
        did = d.q("select key, count(*) n from turns where team=? and state='done' group by key having n>1", tid)
        assert not did   # nothing was done twice

    def test_it_goes_on_after_a_restart(desk):
        d = desk
        tid = start(d)
        until(lambda: d.team(tid)["round"] >= 2, 30)
        d.hold = True
        until(lambda: not d.team_procs and not d.team_threads[tid].is_alive())
        assert d.team(tid)["state"] == "on"
        d.teams_start()
        assert team(d, tid)["asked"] == "done?"

    def test_the_owner_beats_the_votes(desk):
        d = desk
        tid = start(d)
        t = team(d, tid)
        best, before = t["best"], [c["try"] for c in t["changed"]][-2]
        d.team_do(tid, "verdict", {"try": best, "like": -1, "text": "boring"})
        t = d.team(tid)
        assert t["best"] == before and d.a_try(best)["state"] == "disliked"
        assert d.trust(tid, next(m["id"] for m in t["members"] if m["place"] == "voter"))[0] < 1   # they had voted for it
        other = d.tries(tid)[0]["id"]
        d.team_do(tid, "verdict", {"try": other, "like": 1, "text": "this!"})
        assert d.team(tid)["best"] == other
        d.answer(card(d, tid)["id"], {"0": "No, keep going"}, "make it blue")
        until(lambda: d.team(tid)["round"] > t["round"], 30)
        team(d, tid, "ask")
        assert any("make it blue" in x["prompt"] and "DID NOT LIKE: boring" in x["prompt"] for x in d.log())

    def test_files_and_skills_go_to_who_needs_them(desk):
        d = desk
        tid = d.new_team(d.module.OWNER, "Find the best number there is")
        d.team_file(tid, "how.md", b"---\nname: how\ndescription: how to count\n---\nAlways count SECRETSKILL.")
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("funny/SKILL.md", "---\nname: funny\ndescription: be funny\n---\nBe funny.")
            f.writestr("funny/more/tips.md", "Tip one.")
            f.writestr("../../evil.py", "print('x')")
        d.team_file(tid, "funny.skill", z.getvalue())
        d.team_file(tid, "../../../out.txt", b"stays inside")
        files = d.team(tid)["files"]
        assert set(files) == {"how.md", "funny.md", "out.txt"} and files["how.md"]["skill"] and files["funny.md"]["skill"] and not files["out.txt"]["skill"]
        assert "Tip one." in d.file_text(tid, "funny.md") and not list(d.module.HOME.parent.glob("evil*"))
        d.team_do(tid, "start", {})
        until(lambda: d.team(tid)["round"] >= 2, 30)
        d.team_file(tid, "late.md", b"NEWFILE")
        t = team(d, tid)
        if t["files"]["late.md"]["new"]:
            d.team_do(tid, "go", {})
            until(lambda: not d.team(tid)["files"]["late.md"]["new"], 20)
        have = {m["name"]: m["files"] for m in d.team(tid)["members"]}
        assert have["Maker a cook"] == ["how.md"] and have["Voter Ann"] == ["late.md"] and have["Voter Bo"] == []

    def test_a_full_plan_rests_and_the_share_ends_it(desk, monkeypatch):
        d = desk
        monkeypatch.setenv("FAKE_NOW", "0.95")
        d.signed["codex"] = "missing"
        tid = start(d, bend={"must": False}, monkeypatch=monkeypatch)
        t = team(d, tid, "rest")
        assert "Claude used 95% of its 5 hours" in t["why"] and "Resting" in card(d, tid)["note"]
        n = d.turns_of(tid)
        d.team_do(tid, "stop", {})
        until(lambda: not d.team_threads[tid].is_alive(), 10)
        assert d.turns_of(tid) == n
        monkeypatch.setenv("FAKE_NOW", "0.1")
        d.rooms = {"claude": {"now": [5, 0], "week": [20, 0], "at": 0}}
        d.team_do(tid, "go", {})
        until(lambda: d.team(tid)["seen"].get("claude") == 20, 30)
        monkeypatch.setenv("FAKE_WEEK", "0.32")   # 12 points of the week gone, more than this team's 10
        t = team(d, tid)
        assert t["asked"] == "more?" and "share" in card(d, tid)["note"], (t["state"], t["asked"], t["round"], t["spent"], t["seen"], d.rooms, card(d, tid)["note"])

    def test_a_failing_agent_is_replaced(desk, monkeypatch):
        d = desk
        tid = start(d, bend={"maker_fails": "codex"}, monkeypatch=monkeypatch)
        assert team(d, tid)["asked"] == "done?"
        assert {x["agent"] for x in d.tries(tid)} == {"claude"}

    def test_trouble_is_said(desk, monkeypatch):
        d = desk
        tid = start(d, bend={"lead": "bad"}, monkeypatch=monkeypatch)
        t = team(d, tid, "trouble")
        assert t["state"] == "trouble" and card(d, tid)["stuck"] and "JSON" in card(d, tid)["note"]

    def test_several_different_ones(desk, monkeypatch):
        d = desk
        tid = start(d, bend={"want": 2, "step": 25}, monkeypatch=monkeypatch)
        t = team(d, tid)
        assert len(t["winners"]) == 2 and t["asked"] == "done?"

    def test_no_gain_asks(desk, monkeypatch):
        d = desk
        tid = start(d, bend={"flat": True}, monkeypatch=monkeypatch)
        t = team(d, tid, s=60)
        assert t["asked"] == "more?" and "without anything better" in card(d, tid)["note"]
        assert len([k for k in d.q("select key from turns where team=? and place='scout'", tid)]) > 1   # it went looking again

    TEST = {"what": "seconds", "file": "team_test.py", "code": "print('SCORE:', open('speed.txt').read())", "run": "python team_test.py", "better": "lower", "target": 20}

    def repo(tmp_path):
        app = tmp_path / "app"
        app.mkdir()
        (app / "speed.txt").write_text("100")
        for c in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start"]):
            subprocess.run(["git", "-C", str(app), *c], check=True)
        return app

    def test_code_is_measured_for_real(desk, tmp_path, monkeypatch):
        d, app = desk, repo(tmp_path)
        tid = start(d, "Make it fast", {"test": TEST, "must": None}, monkeypatch, folder="app")
        t = team(d, tid)
        assert t["asked"] == "done?" and t["base"]["number"] == 100, card(d, tid)["note"]
        best = d.a_try(t["best"])   # its checker could not see one thing from the change alone: that is not a no
        assert best["marks"]["asks"][0]["yes"] is None
        assert best["marks"]["number"] <= 21 and "The change:" in best["text"]
        assert (app / "speed.txt").read_text() == "100"   # the owner's own files were never touched
        assert not d.q("select 1 from turns where key like '%/vote/%'")   # a number needs no votes
        assert all("ran to its end and passed" in x["prompt"] for x in d.log() if "You see a result for the first time" in x["prompt"])   # the checker knows what was measured, so it does not guess
        d.answer(card(d, tid)["id"], {"0": "Yes"})
        branch = re.search(r"branch (desk/\S+)\.", d.result(card(d, tid)["id"]))[1]
        assert float(subprocess.run(["git", "-C", str(app), "show", f"{branch}:speed.txt"], capture_output=True, text=True).stdout) == best["marks"]["number"]
        assert "team_test.py" not in subprocess.run(["git", "-C", str(app), "ls-tree", "--name-only", branch], capture_output=True, text=True).stdout
        left = subprocess.run(["git", "-C", str(app), "branch", "--list", "desk/*"], capture_output=True, text=True).stdout.split()
        assert len(left) < len(d.tries(tid)) + 1   # what lost is cleaned up

    def test_an_agent_can_ask_for_a_team_but_not_start_it(desk):
        d = desk
        said = good(d, "codex", "start_team", goal="Find the best number there is", files=[{"name": "../funny.md", "text": "---\nname: funny\ndescription: how to be funny\n---\nBe short."}])
        c = named(d, "Find the best number there is")[0]
        assert "yes" in said and c["state"] == "approval" and not d.turns_of(c["loop"])
        assert d.team(c["loop"])["files"]["funny.md"]["skill"]
        with pytest.raises(ValueError):
            d.answer(c["id"], {"0": "Yes"}, who="Codex")
        d.answer(c["id"], {"0": "Yes"})
        team(d, c["loop"])
        assert json.loads(good(d, "claude", "teams"))[0]["best"].startswith("worth")

    def test_the_owner_builds_the_team_too(desk):
        d = desk
        tid = start(d)
        until(lambda: d.team(tid)["members"], 20)
        d.team_do(tid, "stop", {})
        ms = d.team(tid)["members"]
        d.team_do(tid, "member", {"id": ms[1]["id"], "name": "Boss", "job": "Think big.", "size": "big", "agent": "codex"})
        d.team_do(tid, "member", {"place": "maker", "name": "Sixth", "job": "x"})
        d.team_do(tid, "member", {"id": ms[0]["id"], "off": True})
        t = d.team(tid)
        assert t["members"][0]["name"] == "Boss" and t["members"][0]["agent"] == "codex" and t["members"][-1]["name"] == "Sixth"
        eyes = next(m for m in t["members"] if m["place"] == "checker")
        with pytest.raises(ValueError):
            d.team_do(tid, "member", {"id": eyes["id"], "off": True})

    def test_the_page_calls(desk):
        d = desk
        key = d.page_key
        assert post("/api/team/new", {"goal": "Find the best number there is"}) == 403
        assert post("/api/team/new", {"goal": "x"}, key) == 400
        assert post("/api/team/new", {"goal": "Find the best number there is", "folder": "app"}, key) == 400   # not a repo
        assert post("/api/team/new", {"goal": "Find the best number there is"}, key) == 200
        tid = d.teams_short()[0]["id"]
        assert post(f"/api/team/file?team={tid}&name=a%20b.md", "hello", key) == 200 and "a b.md" in d.team(tid)["files"]
        assert post(f"/api/team/file?team={tid}&name=a.md", "hello") == 403
        assert post("/api/team/do", {"team": tid, "do": "start"}, key) == 200
        team(d, tid)
        face = json.loads(json.dumps(d.team_face(tid)))
        assert face["best"] and face["used"] and face["rooms"]["claude"]["week"][0] == 20 and face["rooms"]["codex"]["week"][0] == 7
        assert post("/api/team/do", {"team": tid, "do": "drop"}, key) == 200
        assert not d.teams_short() and not d.q("select * from cards where gate='team'") and not (d.module.HOME / "teams" / tid).exists()
