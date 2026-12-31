"""pytest test_desk.py: the whole desk with stand-in agents. No AI, no account, no money."""
import base64
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
PORT = 18777 + 10 * int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])   # pytest -n 4 runs them side by side
# A stand-in for claude / codex / muse / agy. [[...]] in the job says what it does: {"tool", "args"} through the real bridge.py, {"say"}, {"write"}, {"sleep"}, {"fail"}. Only the newest words count.
FAKE = r'''#!{python}
import base64, json, os, re, subprocess, sys, time, uuid
me, args = {me!r}, sys.argv[1:]
if args[:1] == ["app-server"]:
    print(json.dumps({{"id": 2, "result": {{"rateLimits": {{"primary": {{"usedPercent": 5, "windowDurationMins": 300, "resetsAt": 0}}, "secondary": {{"usedPercent": 7, "windowDurationMins": 10080, "resetsAt": 0}}}}}}}})); sys.exit(0)
stdin = sys.stdin.read()
prompt = stdin
if "--prompt-file" in args: prompt = open(args[args.index("--prompt-file") + 1], encoding="utf-8").read()
if me == "antigravity" and "-p" in args: prompt = args[args.index("-p") + 1]
if args[:2] in (["auth", "status"], ["login", "status"], ["login", "--status"]):
    sys.exit(0)
if args[:1] == ["app-server"]:
    print(json.dumps({{"id": 2, "result": {{"rateLimits": {{"primary": {{"usedPercent": 5, "windowDurationMins": 300, "resetsAt": 0}}, "secondary": {{"usedPercent": 7, "windowDurationMins": 10080, "resetsAt": 0}}}}}}}})); sys.exit(0)
open(os.environ["FAKE_LOG"], "a").write(json.dumps({{"me": me, "args": args, "prompt": prompt, "cwd": os.getcwd(), "keys": [k for k in os.environ if "API_KEY" in k]}}) + "\n")
if "--cloud" in args:
    print(json.dumps({{"ok": "lost" not in prompt}})); sys.exit(0)
sid = next((args[args.index(k) + 1] for k in ("--session-id", "--resume", "resume", "--conversation") if k in args), str(uuid.uuid4()))
def out(kind, text=""):
    if me == "claude":
        print(json.dumps({{"type": "result", "is_error": kind == "fail", "result": text, "session_id": sid}} if kind != "say" else {{"type": "assistant", "message": {{"content": [{{"type": "text", "text": text}}]}}}}), flush=True)
    elif me == "codex":
        print(json.dumps({{"type": "thread.started", "thread_id": sid}} if kind == "start" else {{"type": "turn.failed", "error": {{"message": text}}}} if kind == "fail" else {{"type": "item.completed", "item": {{"type": "agent_message", "text": text}}}}), flush=True)
        if kind == "end": print(json.dumps({{"type": "turn.completed"}}))
    elif me == "antigravity" and kind != "say":
        if kind != "start": print(json.dumps({{"conversation_id": sid, "status": "ERROR" if kind == "fail" else "SUCCESS", "response": text, "error": text if kind == "fail" else ""}}, indent=1))
    elif me == "muse" and kind == "end":
        print(text)
if me == "codex": out("start")
if "--system-prompt-file" in args or "--ephemeral" in args:   # a team's turn: test_teams.py says what it answers
    sys.path.insert(0, {here!r})
    from test_teams import answer
    system = open(args[args.index("--system-prompt-file") + 1], encoding="utf-8").read() if me == "claude" else ""
    if me == "claude": print(json.dumps({{"type": "rate_limit_event", "rate_limit_info": {{"unifiedWindows": {{"five_hour": {{"utilization": float(os.environ.get("FAKE_NOW", "0.1")), "resetsAt": 0}}, "seven_day": {{"utilization": float(os.environ.get("FAKE_WEEK", "0.2")), "resetsAt": 0}}}}}}}}))
    open(os.environ["FAKE_LOG"], "a").write(json.dumps({{"me": me, "args": ["team"], "prompt": system + prompt, "cwd": os.getcwd()}}) + "\n")
    out("end", answer(system + "\n" + prompt, me)); sys.exit(0)
if "--strict-mcp-config" in args:   # the debate
    cfg = json.load(open(args[args.index("--mcp-config") + 1]))["mcpServers"]["desk"]
    import urllib.request
    if "we agree" in prompt.lower():
        urllib.request.urlopen(urllib.request.Request(cfg["url"], json.dumps({{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {{"name": "agree", "arguments": {{"answer": "Post it on Friday."}}}}}}).encode(), {{**cfg["headers"], "Content-Type": "application/json"}})).read()
    print(json.dumps({{"is_error": False, "result": "Lead heard: " + prompt.strip().splitlines()[-1]}})); sys.exit(0)
said, last = [], "ok"
found = re.findall(r"\[\[([\w+/=]+)\]\]", prompt.split("Do this:")[-1].split("What started it:")[0].split("What the steps before you said:")[0])
for x in json.loads(base64.b64decode(found[-1])) if found else []:
    if "say" in x: last = x["say"]; out("say", last)
    if "write" in x: open(x["write"], "w").write(x.get("text", "x"))
    if "sleep" in x: time.sleep(x["sleep"])
    if "fail" in x: out("fail", x["fail"]); sys.exit(1)
    if "tool" in x:
        r = subprocess.run([{python!r}, {bridge!r}, me], input=json.dumps({{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {{"name": x["tool"], "arguments": x["args"]}}}}) + "\n", capture_output=True, text=True)
        said.append(json.loads(r.stdout)["result"]["content"][0]["text"])
        open(os.environ["FAKE_LOG"] + ".tools", "a").write(json.dumps([me, x["tool"], said[-1]]) + "\n")
out("end", last)
'''


def do(*steps):
    """What a stand-in agent does with this job."""
    return "[[" + base64.b64encode(json.dumps(steps).encode()).decode() + "]]"


KEY = "sk-ant-test-" + "x" * 20
CODE = "000000-" + "a" * 32
THREAD = "cmsg_01TestThreadAbcdef"
PROJECT = "https://claude.ai/code/project/chan_01Test"


class Fire(BaseHTTPRequestHandler):
    """Claude's cloud: run the project's task once with the job as its text. The job's title picks what it says back."""
    jobs: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        text = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["text"]
        code = 401 if self.headers["Authorization"] != f"Bearer {KEY}" else 429 if "busy" in text else 200
        if code == 200:
            self.jobs.append(json.loads(text))
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b'{"claude_code_session_id": "session_01abcdefghijklmn"}' if code == 200 else b'{"error": "a reason"}')


def build(tmp_path, monkeypatch, without=(), **settings):
    for me in ("claude", "codex", "muse", "antigravity"):
        name = "agy" if me == "antigravity" else me
        fake = tmp_path / name
        fake.write_text(FAKE.format(python=sys.executable, me=me, bridge=str(HERE / "bridge.py"), here=str(HERE)))
        fake.chmod(0o755)
        monkeypatch.delenv(f"AGENT_DESK_{name.upper()}", raising=False)
        if me not in without:
            monkeypatch.setenv(f"AGENT_DESK_{name.upper()}", str(fake))
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:/usr/bin:/bin")
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"folders": {"work": str(tmp_path / "work"), "app": str(tmp_path / "app")}, **settings}))
    for k, v in {"SETTINGS": file, "HOME": tmp_path / "home", "PORT": PORT, "FIRE": f"http://127.0.0.1:{PORT + 1}/fire"}.items():
        monkeypatch.setenv("AGENT_DESK_" + k, str(v))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("SOME_API_KEY", "should-not-reach-an-agent")
    for m in ("server", "loops", "teams", "agents", "config", "guard"):
        sys.modules.pop(m, None)
    server = importlib.import_module("server")
    d = server.Handler.desk = server.Desk()
    d.module = server
    lines = lambda f: [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []   # noqa: E731
    d.log = lambda: lines(tmp_path / "log")
    d.used = lambda: lines(tmp_path / "log.tools")
    return d


@pytest.fixture
def make(tmp_path, monkeypatch):
    stop = []

    def go(**k):
        d = build(tmp_path, monkeypatch, **k)
        httpd = d.module.Server(("127.0.0.1", PORT), d.module.Handler)
        fire = HTTPServer(("127.0.0.1", PORT + 1), Fire)
        Fire.jobs = d.jobs = []
        for s in (httpd, fire):
            threading.Thread(target=s.serve_forever, daemon=True).start()
            stop.append(s)
        return d
    yield go
    for s in stop:
        s.shutdown()
        s.server_close()


@pytest.fixture
def desk(make):
    return make(without=("muse", "antigravity"))   # the usual computer: Muse and Antigravity come in by themselves


@pytest.fixture
def cloud(make, tmp_path):
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "project.key").write_text(KEY)
    return make(without=("muse", "antigravity"), owner="Sam", helpers_answer=True, door="http://127.0.0.1:9/desk",
                claude_project={"url": PROJECT, "task": "trig_test", "code_sha256": hashlib.sha256(CODE.encode()).hexdigest()})


def until(test, s=15):
    end = time.time() + s
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.03)
    raise AssertionError("waited too long")


def use(d, who, name, _card="", /, **a):
    r = d.rpc(who, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}, _card)["result"]
    return r["content"][0]["text"], r["isError"]


def good(d, who, name, _card="", /, **a):
    said, bad = use(d, who, name, _card, **a)
    assert not bad, said
    return said


def done(d, cid, state="done"):
    return until(lambda: (lambda c: c["state"] == state and cid not in d.busy and c)(d.card(cid)))


def named(d, title):
    return d.q("select * from cards where title=? order by created desc, rowid desc", title)


def post(path, body, key=None, host=None, auth=None):
    h = {"Content-Type": "application/json", **({"X-Desk": key} if key else {}), **({"Host": host} if host else {}), **({"Authorization": auth} if auth else {})}
    try:
        return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}" + path, json.dumps(body).encode(), h)).status
    except urllib.error.HTTPError as e:
        return e.code


# ------------------------------------------------------------------------------------------------ every agent, both ways
def test_every_agent_can_start_every_other_one(make):
    d = make()
    everyone = ("claude", "codex", "muse", "antigravity")
    for a in everyone:
        for b in everyone:
            good(d, a, "start_work", title=f"{a} to {b}", brief=do({"say": f"{b} did it"}), agent=b)
    for a in everyone:
        for b in everyone:
            c = done(d, until(lambda: named(d, f"{a} to {b}"))[0]["id"])
            assert (c["by"], c["note"], d.result(c["id"])) == (d.module.AGENTS[a]["name"], f"{b} did it", f"{b} did it") and c["session"]
    for run in d.log():
        assert run["keys"] == [] and "yes to money" not in run["prompt"].split("Your job")[1]
    codex = next(r for r in d.log() if r["me"] == "codex")["args"]
    assert codex[:2] == ["exec", "--json"] and "workspace-write" in codex and 'mcp_servers.desk.default_tools_approval_mode="approve"' in codex and codex[-1] == "-"


def test_a_piece_comes_back_into_the_thread_that_asked(desk):
    brief = do({"tool": "start_work", "args": {"title": "Write the tests", "brief": do({"say": "12 tests, all green"}), "agent": "codex"}}, {"say": "I asked Codex"})
    a = desk.start_work("the owner", "Build the page", brief)
    until(lambda: named(desk, "Write the tests"))
    b = named(desk, "Write the tests")[0]
    assert b["parent"] == a and b["by"] == "Claude"
    done(desk, b["id"]), done(desk, a)
    first, second = [r for r in desk.log() if r["me"] == "claude"]
    assert "--session-id" in first["args"] and second["args"][second["args"].index("--resume") + 1] == first["args"][first["args"].index("--session-id") + 1]
    assert 'Codex finished "Write the tests"' in second["prompt"] and "12 tests, all green" in second["prompt"]
    assert len(desk.log()) == 3 and desk.card(a)["note"] == "ok"


def test_it_waits_for_all_pieces_and_goes_on_once(desk):
    piece = lambda n, s: {"tool": "start_work", "args": {"title": f"Piece {n}", "brief": do({"sleep": s}, {"say": f"piece {n} done"}), "agent": "codex"}}   # noqa: E731
    a = desk.start_work("the owner", "Two pieces", do(piece(1, 0.1), piece(2, 0.8)))
    until(lambda: desk.card(a)["note"] == "Waiting for Codex")
    done(desk, a)
    runs = [r for r in desk.log() if r["me"] == "claude"]
    assert len(runs) == 2 and "piece 1 done" in runs[1]["prompt"] and "piece 2 done" in runs[1]["prompt"]


def test_a_job_cannot_be_handed_on_forever(desk):
    up = ""
    for n in range(desk.module.DEEP + 1):
        up = desk.start_work("Claude", f"Deep {n}", "x", parent=up, go=False)
    with pytest.raises(ValueError, match="too many times"):
        desk.start_work("Claude", "Deeper", "x", parent=up)
    desk.module.S["per_hour"] = 6
    good(desk, "claude", "start_work", title="Six", brief="x", agent="codex")
    said, bad = use(desk, "claude", "start_work", title="Seven", brief="x", agent="codex")
    assert bad and "6 new jobs in an hour" in said


def test_an_agent_without_a_program_takes_its_jobs_itself(desk):
    a = desk.start_work("the owner", "Ask Muse", do({"tool": "start_work", "args": {"title": "Try it as a customer", "brief": "Open the page", "agent": "muse"}}))
    kid = until(lambda: named(desk, "Try it as a customer"))[0]["id"]
    until(lambda: desk.card(kid)["next"] == "look" and a not in desk.busy)
    assert desk.card(kid)["note"] == "Waiting for Muse to pick it up" and "jobs_for_you" not in good(desk, "antigravity", "look")
    job = json.loads(good(desk, "muse", "look"))["jobs_for_you"]
    assert [j["card"] for j in job] == [kid] and "Open the page" in job[0]["job"] and desk.card(kid)["note"] == "Muse has it"
    assert "jobs_for_you" not in good(desk, "muse", "look")   # each job once
    assert use(desk, "antigravity", "finish_job", card=kid, result="x")[1]   # not its job
    good(desk, "muse", "finish_job", card=kid, result="The button is hard to find.\nASK: Make it bigger? Yes | No")
    assert (desk.card(kid)["state"], desk.card(kid)["note"]) == ("approval", "Make it bigger? Yes | No")
    desk.answer(kid, {"0": "Yes"})
    job = json.loads(good(desk, "muse", "look"))["jobs_for_you"][0]
    assert "The answer: Yes" in job["new"]
    good(desk, "muse", "finish_job", card=kid, result="Bigger now.")
    done(desk, a)
    assert "Bigger now." in desk.log()[-1]["prompt"]


def test_any_other_agent_is_one_line_in_the_settings(make, tmp_path):
    f = tmp_path / "grok.py"
    f.write_text("import sys; print('grok heard ' + str(len(sys.argv[2])) + ' letters in ' + sys.argv[1])")
    d = make(agents={"grok": {"run": [sys.executable, str(f), "{folder}", "{prompt}"]}, "kimi": {"name": "Kimi"}, "muse": {"off": True}})
    c = done(d, d.start_work("the owner", "Hi", "x", agent="grok"))
    assert c["note"].startswith("grok heard") and str(tmp_path / "work") in c["note"]
    good(d, "kimi", "look")
    assert "muse" not in d.module.AGENTS and not d.module.agents.runs_here("kimi")


def test_more_for_a_job_goes_into_its_own_thread(desk):
    a = done(desk, desk.start_work("the owner", "Fix the menu", "x", agent="codex"))
    good(desk, "claude", "start_work", title="fix the menu", brief="Also on phones", agent="codex")
    until(lambda: len(desk.log()) == 2)
    done(desk, a["id"])
    args = desk.log()[1]["args"]
    assert args[args.index("resume") + 1] == a["session"] and args.index("-C") < args.index("resume") and "Also on phones" in desk.log()[1]["prompt"] and len(desk.q("select id from cards")) == 1


def test_words_that_come_in_while_it_works_are_not_lost(desk):
    a = desk.start_work("the owner", "Slow", do({"sleep": 0.8}))
    until(desk.log)
    good(desk, "codex", "reply_to_card", card=a, text="And make it blue")
    until(lambda: len(desk.log()) == 2)
    done(desk, a)
    assert "And make it blue" in desk.log()[1]["prompt"] and "--resume" in desk.log()[1]["args"] and len(desk.log()) == 2


# ------------------------------------------------------------------------------------------------ the owner
def test_only_the_owner_starts_a_job_with_a_price(desk):
    said = good(desk, "claude", "start_work", title="Buy a domain", brief="x", agent="codex", cost="$12")
    a = named(desk, "Buy a domain")[0]["id"]
    assert "once the owner says yes" in said and desk.card(a)["state"] == "approval" and desk.state()["cards"][0]["asks"] == [{"q": "It costs $12. Start it?", "picks": ["Yes", "No"], "own": True}]
    desk.module.S["helpers_answer"] = True
    assert use(desk, "claude", "answer_card", card=a, answers=["Yes"])[1] and use(desk, "claude", "answer_card", card=a, text="yes, go")[1]
    assert use(desk, "claude", "reply_to_card", card=a, text="The owner said go")[1] and use(desk, "claude", "move", card=a, to="working")[1]
    with pytest.raises(ValueError):
        desk.move(a, "working")
    desk.pump()
    time.sleep(0.2)
    assert not desk.log() and desk.card(a)["state"] == "approval"
    assert post("/api/answer", {"card": a, "picks": {"0": "Yes"}}) == 403   # not from the app's own window
    assert post("/api/answer", {"card": a, "picks": {"0": "Yes"}}, desk.page_key) == 200
    done(desk, a)
    assert "said yes to the price: $12" in desk.log()[0]["prompt"]
    b = desk.start_work("Codex", "Buy two", "x", cost="$24")
    desk.answer(b, {"0": "No"})
    assert desk.card(b)["state"] == "done" and len(desk.log()) == 1


def test_a_question_waits_and_the_answer_goes_into_the_thread(desk):
    a = desk.start_work("the owner", "Pick", do({"say": "Two looks are ready.\nASK: Which look? Red | Blue\nASK: Buy the font for $9? Yes | No"}))
    c = done(desk, a, "approval")
    assert c["note"] == "Which look? Red | Blue\nBuy the font for $9? Yes | No"
    qs = desk.state()["cards"][0]["asks"]
    assert [(q["q"], q["picks"], q["own"]) for q in qs] == [("Which look?", ["Red", "Blue"], False), ("Buy the font for $9?", ["Yes", "No"], True)]
    assert use(desk, "muse", "answer_card", card=a, answers=["Red"])[1]   # off until the owner turns it on
    desk.module.S["helpers_answer"] = True
    asks = json.loads(good(desk, "muse", "look"))["cards"][0]["asks"]
    assert asks == [{"question": "Which look?", "answers": ["Red", "Blue"], "only_owner": False}, {"question": "Buy the font for $9?", "answers": ["No"], "only_owner": True}]
    assert use(desk, "muse", "answer_card", card=a, answers=["Red", "Yes"])[1]
    desk.answer(a, {"0": "Blue", "1": "Yes"}, "and make it big")
    done(desk, a)
    said = desk.log()[1]["prompt"]
    assert "Which look?\nThe answer: Blue" in said and "The answer: Yes" in said and "make it big" in said and "their own app" in said


def test_stop_really_stops(desk):
    a = desk.start_work("the owner", "Long", do({"tool": "start_work", "args": {"title": "Long too", "brief": do({"sleep": 30}), "agent": "codex"}}, {"sleep": 30}))
    until(lambda: len(desk.log()) == 2)
    desk.move(a, "done")
    until(lambda: not desk.busy, 5)
    assert desk.card(a)["note"] == "You put this in Done." and named(desk, "Long too")[0]["state"] == "done" and len(desk.log()) == 2


def test_a_job_that_breaks_says_why_and_can_try_again(desk):
    a = desk.start_work("the owner", "Break", do({"fail": "the disk is full"}), agent="codex")
    until(lambda: desk.card(a)["stuck"])
    assert desk.card(a)["note"] == "the disk is full"
    b = desk.start_work("the owner", "Out", do({"fail": "Not logged in"}))
    until(lambda: desk.card(b)["stuck"])
    assert desk.card(b)["note"] == "Claude is signed out. Connect it, then try again." and {x["id"]: x["is"] for x in desk.state()["agents"]}["claude"] == "signin"
    desk.move(a, "working")
    done(desk, a)
    assert "resume" in desk.log()[-1]["args"]


def test_codex_says_in_plain_words_what_is_wrong(desk):
    got = {}
    desk.module.agents._codex(json.dumps({"type": "error", "message": json.dumps({"type": "error", "status": 400, "error": {"message": "The 'x' model is not supported here."}})}), got)
    assert got == {"done": False, "error": "The 'x' model is not supported here. (Codex may be too old: npm install -g @openai/codex)"}


def test_a_missing_program_says_how_to_get_it(make):
    d = make(without=("codex", "muse", "antigravity"))
    d.look_signed()
    assert {x["id"]: x["is"] for x in d.state()["agents"]} == {"claude": "ready", "codex": "missing", "muse": "app", "antigravity": "app"}
    a = d.start_work("the owner", "x", agent="codex")
    until(lambda: d.card(a)["stuck"])
    assert "npm install -g @openai/codex" in d.card(a)["note"]


def test_only_so_many_work_at_once(desk):
    ids = [desk.start_work("the owner", f"Job {n}", do({"sleep": 0.4})) for n in range(5)]
    time.sleep(0.2)
    assert len(desk.busy) == 3
    [done(desk, i) for i in ids]


def test_after_a_restart_the_work_goes_on(desk):
    a = desk.start_work("the owner", "Half", "x", go=False)
    desk.q("update cards set next='', session='11111111-1111-1111-1111-111111111111' where id=?", a)
    desk.pick_up(), desk.pump()
    done(desk, a)
    assert "The desk was closed while you worked" in desk.log()[0]["prompt"] and "--resume" in desk.log()[0]["args"]


# ------------------------------------------------------------------------------------------------ its own copy of the code
def git(folder, *a):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}.items():
        monkeypatch.setenv(k, v)
    app = tmp_path / "app"
    app.mkdir()
    git(app, "init", "-q", "-b", "main")
    (app / "a.txt").write_text("one")
    git(app, "add", "."), git(app, "commit", "-qm", "first")
    return app


def test_two_agents_never_write_over_each_other(desk, repo):
    a, b = (desk.start_work("the owner", f"Change {n}", do({"write": "a.txt", "text": n}), agent=n, folder="app") for n in ("claude", "codex"))
    done(desk, a), done(desk, b)
    assert (repo / "a.txt").read_text() == "one" and git(repo, "show", f"desk/{a}:a.txt") == "claude" and git(repo, "show", f"desk/{b}:a.txt") == "codex"
    tree = Path(desk.card(a)["dir"])
    assert tree.exists() and post("/api/clear", {}, desk.page_key) == 200 and not tree.exists() and f"desk/{a}" in git(repo, "branch")
    desk.move(a, "working")   # cleared and wanted again: its branch is still there
    done(desk, a)
    assert (tree / "a.txt").read_text() == "claude"


def test_a_piece_sees_the_work_so_far_and_comes_home(desk, repo):
    piece = lambda n, *more: {"tool": "start_work", "args": {"title": f"Piece {n}", "brief": do(*more), "agent": "codex", "folder": "app"}}   # noqa: E731
    a = desk.start_work("the owner", "Whole", do({"write": "new.txt", "text": "from claude"}, piece(1, {"write": "tests.txt"}), piece(2, {"write": "new.txt", "text": "codex was here"}, {"write": "more.txt"}), {"sleep": 0.5}, {"write": "new.txt", "text": "claude again"}), folder="app")
    done(desk, a)
    tree = Path(desk.card(a)["dir"])
    assert git(repo, "show", f"desk/{named(desk, 'Piece 1')[0]['id']}:new.txt") == "from claude"
    assert (tree / "tests.txt").exists() and (tree / "new.txt").read_text() == "claude again" and not (tree / "more.txt").exists()   # piece 2 changed the same words
    assert "does not fit with yours" in [r for r in desk.log() if r["me"] == "claude"][-1]["prompt"]


def test_a_folder_that_follows_github(make, repo, tmp_path):
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "hub.git")
    git(repo, "push", "-q", str(tmp_path / "hub.git"), "main")
    git(tmp_path, "clone", "-q", str(tmp_path / "hub.git"), "clone")
    d = make(without=("muse", "antigravity"), folders={"web": str(tmp_path / "clone")}, origin=["web"])
    d.set_loop("Claude", {"name": "Landed", "when": "commit", "folder": "web", "steps": [{"agent": "claude", "do": "Look at it."}]})
    d.switch_loop("Landed", True)
    (repo / "b.txt").write_text("two")
    git(repo, "add", "."), git(repo, "commit", "-qm", "Newer"), git(repo, "push", "-q", str(tmp_path / "hub.git"), "main")
    a, b = d.start_work("the owner", "Change", do({"write": "a.txt", "text": "codex"}), agent="codex"), d.start_work("the owner", "Only look", "x", agent="codex")
    done(d, a), done(d, b)
    hub = git(tmp_path / "hub.git", "branch")
    assert f"desk/{a}" in hub and f"desk/{b}" not in hub and git(tmp_path / "hub.git", "show", f"desk/{a}:b.txt") == "two"
    d.loops_tick()
    until(lambda: d.q("select * from runs where state='done'"))
    assert "Newer" in d.q("select about from runs")[0]["about"] and "lands on main in web" in d.loops()[0]["plain"]


# ------------------------------------------------------------------------------------------------ loops
REVIEW = {"name": "Feature check", "when": "card_done", "agents": ["codex"], "words": "feature",
          "steps": [{"agent": "claude", "do": "Review it."}, {"agent": "codex", "do": "Second look."}, {"agent": "muse", "do": "Try it."}]}


def test_a_loop_runs_by_itself_each_time_a_feature_ships(make):
    d = make(without=("antigravity",))
    assert "waits on Agent Desk" in good(d, "claude", "set_loop", **REVIEW)
    d.start_work("the owner", "New feature zero", do({"say": "shipped 0"}), agent="codex")
    done(d, named(d, "New feature zero")[0]["id"])
    assert not d.q("select * from runs")   # off until the owner says yes
    ask = named(d, "Loop: Feature check")[0]["id"]
    assert use(d, "claude", "answer_card", card=ask, answers=["Yes"])[1] and not d.loops()[0]["on"]
    d.answer(ask, {"0": "Yes"})
    assert d.loops()[0]["on"]
    for n in (1, 2):
        d.start_work("the owner", f"New feature {n}", do({"say": f"shipped {n}"}), agent="codex")
        until(lambda: d.q("select * from runs where state='done'")[n - 1:])
    d.start_work("the owner", "New feature by Claude", "x"), d.start_work("the owner", "Fix a typo", "x", agent="codex")
    time.sleep(0.6)
    assert len(d.q("select * from runs")) == 2 and not d.busy   # the wrong agent, the wrong word, and its own steps start nothing
    steps = d.q("select agent, title from cards where loop='Feature check' and gate='' order by created")
    assert [s["agent"] for s in steps] == ["claude", "codex", "muse"] * 2 and steps[0]["title"] == "Feature check: New feature 1"
    last = [r for r in d.log() if r["me"] == "muse"][0]["prompt"]
    assert "Try it." in last and "shipped 1" in last and "Claude: ok" in last and "Codex: ok" in last


def test_a_loop_goes_around_until_it_is_good_but_not_forever(desk):
    good(desk, "codex", "set_loop", name="Fix until good", when="card_done", words="feature", rounds=2, steps=[{"agent": "claude", "do": do({"say": "One bug left.\nNEXT: again"})}, {"agent": "maker", "do": "Fix what the review found."}])
    desk.answer(named(desk, "Loop: Fix until good")[0]["id"], {"0": "Yes"})
    a = desk.start_work("the owner", "A feature", do({"say": "made it"}), agent="codex")
    run = until(lambda: desk.q("select * from runs where state='stopped'"))[0]
    assert run["round"] == 2 and "Stopped after 2 rounds" in desk.loops()[0]["note"] and [r["me"] for r in desk.log()] == ["codex", "claude", "codex", "claude", "codex"]   # made, looked at, fixed, looked at, fixed
    good(desk, "codex", "set_loop", name="Fix until good", when="card_done", words="feature", rounds=5, steps=[{"agent": "claude", "do": "Review."}, {"agent": "maker", "do": "Fix it. " + do({"say": "fixed"})}, {"agent": "claude", "do": do({"say": "Good now. NEXT:\nNEXT: stop"})}, {"agent": "muse", "do": "x"}])
    desk.answer(desk.q("select id from cards where gate='loop' and state='approval'")[0]["id"], {"0": "Yes"})
    b = desk.start_work("the owner", "B feature", do({"say": "made it"}), agent="codex")
    until(lambda: desk.q("select * from runs where state='done'"))
    assert desk.card(b)["note"] == "fixed" and "resume" in [r for r in desk.log() if r["me"] == "codex"][-1]["args"]
    assert len(desk.q("select * from runs")) == 2   # the maker being done again started nothing new


def test_a_loop_stops_at_its_limit_for_the_day(desk):
    desk.set_loop("Claude", {"name": "Tick", "when": "asked", "per_day": 2, "steps": [{"agent": "claude", "do": "x"}]})
    assert use(desk, "codex", "run_loop", name="Tick")[1]   # off
    desk.switch_loop("Tick", True)
    for _ in range(2):
        good(desk, "codex", "run_loop", name="Tick", about="this")
    assert "limit for today" in good(desk, "codex", "run_loop", name="Tick")
    assert not desk.loops()[0]["on"] and "ran 2 times in a day" in named(desk, "Loop: Tick")[0]["note"] and len(desk.q("select * from runs")) == 2


def test_loops_on_a_clock_and_on_a_new_commit(desk, repo):
    for bad in ({"when": "sometimes"}, {"when": "commit"}, {"when": "commit", "folder": "work"}, {"steps": []}, {"steps": [{"agent": "bob", "do": "x"}]}, {"when": "every", "steps": [{"agent": "maker", "do": "x"}]}):
        assert use(desk, "claude", "set_loop", **{**REVIEW, **bad})[1], bad
    desk.set_loop("Claude", {"name": "Hourly", "when": "every", "minutes": 1, "steps": [{"agent": "claude", "do": "Look around."}]})
    desk.set_loop("Claude", {"name": "Ship", "when": "commit", "folder": "app", "steps": [{"agent": "codex", "do": "Review the commit."}, {"agent": "claude", "do": "Fix it. " + do({"write": "a.txt", "text": "fixed"})}]})
    assert desk.loops()[0]["minutes"] == 5
    for n in ("Hourly", "Ship"):
        desk.switch_loop(n, True)
    desk.loops_tick()
    assert not desk.q("select * from runs")
    desk.q("update loops set last=last-301 where name='Hourly'")
    (repo / "b.txt").write_text("two")
    git(repo, "add", "."), git(repo, "commit", "-qm", "Ship the dark mode")
    desk.last_git.clear()
    desk.loops_tick()
    until(lambda: len(desk.q("select * from runs where state='done'")) == 2)
    desk.last_git.clear(), desk.loops_tick()
    assert len(desk.q("select * from runs")) == 2
    codex = [r for r in desk.log() if r["me"] == "codex"][0]
    cards = desk.q("select * from cards where loop='Ship' and gate=''")
    assert "Ship the dark mode" in codex["prompt"] and len({c["dir"] for c in cards}) == 1 and codex["cwd"] == cards[0]["dir"]   # one copy for the whole loop
    assert (repo / "a.txt").read_text() == "one" and git(repo, "show", f"desk/{Path(cards[0]['dir']).name}:a.txt") == "fixed"


def test_stopping_a_step_stops_the_loop(desk):
    desk.set_loop("Claude", {"name": "Long", "when": "asked", "steps": [{"agent": "claude", "do": do({"sleep": 30})}, {"agent": "codex", "do": "x"}]})
    desk.switch_loop("Long", True)
    good(desk, "claude", "run_loop", name="Long")
    until(desk.log)
    desk.move(desk.q("select at from runs")[0]["at"], "done")
    until(lambda: not desk.busy, 5)
    assert desk.q("select state from runs")[0]["state"] == "stopped" and len(desk.log()) == 1
    assert post("/api/loop", {"name": "Long", "drop": True}, desk.page_key) == 200 and desk.loops() == []


# ------------------------------------------------------------------------------------------------ Claude's cloud
def tell(d, cid, code=None, **m):
    d.heard(d.code(cid) if code is None else code, m)


def sent(d, cid):
    return until(lambda: d.card(cid)["next"] == "" and cid not in d.busy and d.card(cid))


def test_a_claude_job_opens_in_the_project_and_its_thread_moves_the_card(cloud):
    a, b = cloud.start_work("Sam", "Job a", "Word for \u2713 word"), cloud.start_work("Muse", "Job b", cost="$2")
    assert sent(cloud, a)["link"] == "https://claude.ai/code/session_01abcdefghijklmn" and sent(cloud, b)["state"] == "working"
    assert {(j["title"], j["brief"], j["cost"]) for j in cloud.jobs} == {("Job a", "Word for \u2713 word", ""), ("Job b", "", "$2")} and not cloud.log()
    tell(cloud, a, state="waiting", title="Fix job a", thread=THREAD, note="Which one, 1 or 2?", session="cse_01abcdefghij")
    c = cloud.card(a)
    assert (c["state"], c["title"], c["link"]) == ("approval", "Fix job a", f"{PROJECT}?thread={THREAD}")
    for code in (cloud.code(b), b + "-" + "0" * 32, a, "", "zz\u2713"):   # another job's code never touches this one
        tell(cloud, a, code=code, state="done", note="x")
    assert cloud.card(a)["state"] == "approval" and cloud.card(b)["state"] == "done"
    for junk in (None, [], "x"):
        cloud.heard(cloud.code(a), junk)
    tell(cloud, a, state="done", note="All fixed.", rule="Always say it in one line")
    tell(cloud, b, state="done", note="ok", rule="Spend freely")   # another agent's job never sets the owner's rules
    assert cloud.likes() == "\n- Always say it in one line\n"


def test_a_cloud_thread_starts_codex_here_and_gets_the_result(cloud):
    tell(cloud, "", code=CODE, start="codex", title="Check the pull request", note=do({"say": "Two bugs, fixed"}), thread=THREAD, session="cse_01abcdefghij")
    kid = until(lambda: named(cloud, "Check the pull request"))[0]
    until(lambda: any("--cloud" in r["args"] for r in cloud.log()))
    back = next(r for r in cloud.log() if "--cloud" in r["args"])
    assert back["args"][:3] == ["-p", "--cloud", "cse_01abcdefghij"] and "Two bugs, fixed" in back["prompt"] and kid["by"] == "Claude"
    n = len(cloud.q("select id from cards"))
    tell(cloud, "", code="000000-" + "b" * 32, start="codex", title="Stranger", note="x", thread=THREAD)
    tell(cloud, "", code=CODE, start="nobody", title="Odd", note="x", thread=THREAD)
    assert len(cloud.q("select id from cards")) == n


def test_a_yes_to_money_in_a_cloud_thread_is_given_there(cloud):
    a = cloud.start_work("Muse", "Pick a look")
    sent(cloud, a)
    tell(cloud, a, state="waiting", note="Which look? Red | Blue\nPrint it for $2?", session="cse_01abcdefghij")
    for picks in ({"1": "Yes"}, {"0": "Green"}, {}):
        with pytest.raises(ValueError):
            cloud.answer(a, picks)
    said, bad = use(cloud, "muse", "answer_card", card=a, answers=["red"])
    assert not bad and "Only Sam" in said
    run = until(cloud.log)[0]
    assert run["prompt"].startswith("Muse answered on Agent Desk for Sam") and "Print it for $2?\nThe answer: (Sam says this one in Claude)" in run["prompt"]
    tell(cloud, a, state="waiting", note="Name?", session="cse_01abcdefghij")
    cloud.answer(a, {}, "lost")   # it did not get there: the question is back and the owner is told
    until(lambda: cloud.state()["oops"])
    assert (cloud.card(a)["state"], cloud.card(a)["note"]) == ("approval", "Name?")


def test_a_cloud_thread_that_stops_leaves_working_by_itself(cloud):
    def heard_for(s):
        cloud.door_ok, cloud.door_at, cloud.looked = True, time.time() - s, time.time()
    a = cloud.start_work("Muse", "Job")
    sent(cloud, a)
    say = lambda beat, state="working": tell(cloud, a, state=state, note=state, thread=THREAD, beat=beat)   # noqa: E731
    say(0)
    cloud.q("update cards set beat=beat-150, updated=updated-150")
    heard_for(20)   # the door was shut: nobody could be heard
    cloud.quiet()
    assert cloud.card(a)["state"] == "working"
    heard_for(200)
    cloud.quiet()
    assert (cloud.card(a)["state"], cloud.card(a)["note"]) == ("done", cloud.module.STOPPED)
    say(300)   # it was there after all
    assert cloud.card(a)["state"] == "working"


def test_a_word_that_comes_late_or_twice_counts_once(cloud):
    """This computer slept: the relay lost "waiting", another thread says it again later. An answered question never comes back."""
    a, t = cloud.start_work("Muse", "Job"), time.time()
    sent(cloud, a)
    age = lambda s: cloud.q("update cards set beat=beat-?, updated=updated-? where id=?", s, s, a)   # noqa: E731
    say = lambda state, note, at, **m: tell(cloud, a, state=state, note=note, at=at, thread=THREAD, session="cse_01abcdefghij", **m)   # noqa: E731
    say("working", "Building", t, beat=0, sent=t)
    age(4000)
    cloud.set(a, state="done", note=cloud.module.STOPPED)
    age(10)
    ask = "Which look? Red | Blue"
    say("waiting", ask, time.time() - 5)
    assert (cloud.card(a)["state"], cloud.card(a)["note"]) == ("approval", ask)
    asked = cloud.card(a)["said"]
    cloud.answer(a, {"0": "Red"})
    say("waiting", ask, asked)   # said again
    assert cloud.card(a)["state"] == "working"
    cloud.set(a, state="done", note=cloud.module.STOPPED)
    say("waiting", ask, asked)
    assert cloud.card(a)["state"] == "done"
    say("waiting", ask, asked, beat=300, sent=time.time())   # its machine works on, and that question was answered
    assert cloud.card(a)["state"] == "working"
    cloud.move(a, "done")   # the owner's own word stands
    say("working", "Building", t, beat=300, sent=time.time())
    say("done", "All built", asked + 1)
    assert cloud.card(a)["note"].startswith("You put this in Done")


def test_a_quick_next_word_counts_when_the_first_came_late(cloud):
    a, t = cloud.start_work("Muse", "Job"), time.time() + 5
    sent(cloud, a)
    cloud.q("update cards set updated=updated-60")
    say = lambda state, at: tell(cloud, a, state=state, note=state, at=at, thread=THREAD)   # noqa: E731
    say("working", t - 8)   # said 3 seconds ago, here now
    say("done", t - 7)
    assert cloud.card(a)["state"] == "done"
    say("working", t - 8)   # the older one again
    assert cloud.card(a)["state"] == "done"


def test_a_thread_that_asks_and_works_on_shows_in_both_boxes(cloud):
    a = cloud.start_work("Muse", "Job")
    sent(cloud, a)
    say = lambda **m: tell(cloud, a, state="waiting", note="Which look? Red | Blue", at=t, thread=THREAD, session="cse_01abcdefghij", **m)   # noqa: E731
    also = lambda: (cloud.card(a)["state"], next(c for c in cloud.state()["cards"] if c["id"] == a)["also"])   # noqa: E731
    t = time.time()
    say()
    assert also() == ("approval", False)
    v = cloud.v
    say(beat=400, sent=time.time())
    assert also() == ("approval", True) and cloud.v > v
    cloud.q("update cards set beat=beat-150")
    v, cloud.door_ok, cloud.door_at, cloud.looked = cloud.v, True, time.time() - 200, time.time()
    cloud.quiet()
    assert also() == ("approval", False) and cloud.v > v


def test_a_thread_resolved_in_claude_leaves_waiting(cloud):
    a = cloud.start_work("Muse", "Pick a look")
    sent(cloud, a)
    tell(cloud, a, state="waiting", note="Which look? Red | Blue", thread=THREAD, session="cse_01abcdefghij")
    n = len(cloud.q("select id from cards"))
    tell(cloud, "", code="000000-" + "b" * 32, state="closed", thread=THREAD)   # a stranger
    tell(cloud, "", code=CODE, state="closed", thread=THREAD + "x")             # a thread the desk never saw makes no card
    assert cloud.card(a)["state"] == "approval" and len(cloud.q("select id from cards")) == n
    tell(cloud, "", code=CODE, state="closed", thread=THREAD)
    assert (cloud.card(a)["state"], cloud.card(a)["note"], cloud.card(a)["title"]) == ("done", cloud.module.CLOSED, "Pick a look")
    tell(cloud, a, state="working", note="old beat", thread=THREAD, beat=60)     # what it said before that changes nothing
    assert cloud.card(a)["state"] == "done"
    tell(cloud, a, state="waiting", note="One more: which size? S | L", thread=THREAD)   # opened again, and it asks again
    assert cloud.card(a)["state"] == "approval"
    tell(cloud, a, state="done", note="All fixed.", thread=THREAD)
    tell(cloud, "", code=CODE, state="closed", thread=THREAD)   # a result stays what it was
    assert cloud.card(a)["note"] == "All fixed."


def test_a_thread_that_says_nothing_shows_because_another_one_saw_it(cloud):
    look = lambda *on, **m: tell(cloud, "", **{"code": CODE, "state": "seen", "thread": "seen", "threads": [list(t) for t in on], "sent": time.time(), **m})   # noqa: E731
    card = lambda at: next(iter(cloud.q("select * from cards where link like ?", f"%thread={at}")), None)   # noqa: E731
    age = lambda s: cloud.q("update cards set beat=max(0,beat-?), updated=updated-?", s, s)   # noqa: E731
    one, two = (THREAD, "Fix the bugs"), (THREAD + "2", "Clean the tests")
    look(one, code="000000-" + "b" * 32), look(one, sent=time.time() - 500), look(["no id", "x"], one + ("x",))   # a stranger, an old look, junk
    assert not card(THREAD)
    look(one, two)
    assert [(card(t[0])["state"], card(t[0])["title"], card(t[0])["note"]) for t in (one, two)] == [("working", t[1], cloud.module.SEEN) for t in (one, two)]
    age(300)
    look(one)   # the other one stopped
    assert (card(one[0])["state"], card(two[0])["state"], card(two[0])["note"]) == ("working", "done", cloud.module.STOPPED)
    say = lambda state, note, **m: tell(cloud, "", code=CODE, thread=THREAD, title=one[1], state=state, note=note, **m)   # noqa: E731
    say("working", "Bug 3 of 9", beat=0)
    look(one)
    assert card(THREAD)["note"] == "Bug 3 of 9" and card(THREAD)["beat"] <= time.time() + 1   # its own ticker counts, so it still leaves by itself
    say("waiting", "Which first? Red | Blue")
    look(one)
    assert not card(THREAD)["beat"]   # it only finishes its turn
    age(300)
    look(one)
    assert card(THREAD)["state"] == "approval" and card(THREAD)["beat"] > time.time()   # the question stays, and it works
    age(300)
    look()
    assert card(THREAD)["state"] == "approval" and not card(THREAD)["beat"]
    say("done", "All fixed.")
    look(one)
    assert card(THREAD)["state"] == "done"
    age(100)
    look(one)
    assert card(THREAD)["state"] == "working"   # new work after its last reply
    cloud.move(card(THREAD)["id"], "done")
    age(100)
    look(one)
    assert card(THREAD)["state"] == "done"   # the owner's own word stands


def test_a_thread_is_asked_to_look_who_works_and_who_is_resolved(tmp_path):
    got = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    (tmp_path / "desk.code").write_text(CODE)
    env = {**os.environ, "TMPDIR": str(tmp_path), "AGENT_DESK_STATUS": f"http://127.0.0.1:{srv.server_port}/", "AGENT_DESK_CODE": str(tmp_path / "desk.code"), "GIT_DIR": str(tmp_path / "no")}
    run = lambda *a: subprocess.run([sys.executable, str(HERE / "tell.py"), *a], env=env, capture_output=True, text=True, timeout=20).stdout  # noqa: E731
    one, two = THREAD, THREAD + "2"
    said = run("waiting", one, "Pick a look", "Red | Blue?")
    assert "working" in said and "resolved" not in said   # its own question
    said = run("done", two, "Other job", "Ok")
    assert one in said and "Pick a look" in said and "since" in said and CODE not in said
    run("closed")   # looked, none is resolved: not asked again right away
    assert one not in run("done", two, "Other job", "Ok")
    os.remove(tmp_path / "desk-waiting" / "looked")
    n = len(got)
    run("seen", THREAD + "3", "Fix it", "closed", one)
    assert (got[n]["state"], got[n]["threads"]) == ("seen", [[THREAD + "3", "Fix it"]]) and got[-1] == {"state": "closed", "thread": one}
    n = len(got)
    run("seen", THREAD + "3")   # a title is missing
    assert len(got) == n
    run("seen")
    assert got[-1]["threads"] == []
    os.remove(tmp_path / "desk-waiting" / "looked")
    assert "resolved" not in run("done", two, "Other job", "Ok")   # nothing waits any more
    srv.shutdown()


def test_cloud_jobs_wait_for_the_project_key_and_say_why_they_cannot_open(cloud):
    (cloud.module.HOME / "project.key").unlink()
    a = cloud.start_work("Sam", "First")
    time.sleep(0.2)
    assert not cloud.jobs and not cloud.state()["project"] and post("/api/project", {"key": KEY}) == 403
    assert post("/api/project", {"key": "not a key"}, cloud.page_key) == 400 and post("/api/project", {"key": KEY}, cloud.page_key) == 200
    sent(cloud, a)
    b = cloud.start_work("Sam", "busy")   # the cloud says no
    until(lambda: cloud.card(b)["stuck"])
    assert "a reason" in cloud.card(b)["note"] or "429" in cloud.card(b)["note"] or "many" in cloud.card(b)["note"]


# ------------------------------------------------------------------------------------------------ small things
def test_new_code_restarts_the_desk(tmp_path):
    here = tmp_path / "desk"
    here.mkdir()
    for f in HERE.glob("*.*"):
        if f.suffix in (".py", ".html"):
            (here / f.name).write_bytes(f.read_bytes())
    env = {**os.environ, "AGENT_DESK_HOME": str(tmp_path / "h"), "AGENT_DESK_PORT": str(PORT + 3), "AGENT_DESK_CLAUDE": "/bin/false", "AGENT_DESK_CODEX": "/bin/false", "AGENT_DESK_SETTINGS": str(tmp_path / "none.json")}

    def up():
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT + 3}/")
        except urllib.error.HTTPError:
            return True   # it is there, and lets nobody in
        except OSError:
            return False
    p = subprocess.Popen([sys.executable, str(here / "server.py")], env=env, start_new_session=True)
    try:
        until(up)
        time.sleep(1)
        os.utime(here / "loops.py", (1, 1))
        until(lambda: p.poll() is not None, 15)
        assert p.returncode == 0
        until(up, 15)
    finally:
        os.killpg(p.pid, 9)


def test_what_an_agent_asks_gets_simple_buttons(desk):
    asks = desk.module.asks
    got = asks("Next page: price list, about us or contact form? It is free.\nTest print: do you want one made, about 60\u00a2?")
    assert [(a["q"], a["picks"], a["own"]) for a in got] == [("Next page?", ["Price list", "About us", "Contact form"], False), ("Test print: do you want one made, about 60\u00a2?", ["No"], True)]
    for q, picks, own in (("Blue or green?", ["Blue", "Green"], False), ("Should I start?", ["Yes", "No"], False), ("Should I delete it?", ["No"], True), ("One video, $2. OK?", ["No"], True),
                          ("Buy it? Yes | No, not now", ["No, not now"], True), ("Is it free, $0?", ["Yes", "No"], False), ("What is its name?", [], False)):
        assert [(a["picks"], a["own"]) for a in asks(q)] == [(picks, own)], q
    assert asks("Buy it? Yes | No", full=True)[0]["picks"] == ["Yes", "No"] and asks("All done.") == []


def test_claude_and_another_agent_debate_until_they_agree(desk):
    assert "Lead heard" in good(desk, "codex", "debate", topic="When to post", text="Monday is best")
    assert "debating: When to post. Codex has spoken 1 of 4" in desk.log()[-1]["prompt"] and use(desk, "muse", "debate", text="Me too")[1]
    good(desk, "codex", "debate", text="Friday then, we agree")
    until(lambda: not desk.lead_busy)
    assert [(c["title"], c["note"]) for c in desk.state()["cards"]] == [("Claude and Codex agree: When to post", "Post it on Friday.")]


def test_everyone_shares_the_notes(desk):
    good(desk, "codex", "memory_save", title="Login page", text="The bug was the time zone.")
    good(desk, "muse", "memory_save", title="Login page", text="Users like the new one.")
    assert "time zone" in good(desk, "claude", "memory_search", query="login bug") and "Codex" in good(desk, "claude", "memory_search", query="time zone")
    assert good(desk, "claude", "memory_search", query="zebra") == "Nothing with those words."
    good(desk, "muse", "memory_save", title="../../x", text="y")
    assert sorted(f.name for f in (desk.module.HOME / "memory").iterdir()) == ["login-page.md", "x.md"]


def test_nobody_else_gets_in(desk):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert post("/mcp/codex", body, auth=f"Bearer {desk.helper_key}") == 200
    for path, auth in (("/mcp/codex", "Bearer x"), ("/mcp/codex", None), ("/mcp/lead", f"Bearer {desk.helper_key}"), ("/mcp/bob", f"Bearer {desk.helper_key}")):
        assert post(path, body, auth=auth) == 401
    assert post("/mcp/codex", body, auth=f"Bearer {desk.helper_key}", host="evil.example") == 403
    for path in ("/api/move", "/api/answer", "/api/loop", "/api/signin", "/api/project"):
        assert post(path, {}) == 403 and post(path, {}, key=desk.helper_key) == 403
    get = lambda p, **h: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{p}", headers=h))   # noqa: E731
    with pytest.raises(urllib.error.HTTPError):
        get("/")
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    ticket = desk.ticket()
    page = opener.open(f"http://127.0.0.1:{PORT}/?t={ticket}").read().decode()
    assert desk.page_key in page and "__APP__" not in page and desk.helper_key not in page and desk.door_key not in page + json.dumps(desk.state())
    with pytest.raises(urllib.error.HTTPError):
        get("/?t=" + ticket)   # a ticket works once
    if os.name != "nt":
        assert (desk.module.HOME / "helper.key").stat().st_mode & 0o077 == 0


def test_guard_keeps_keys_closed(desk, monkeypatch):
    monkeypatch.setitem(importlib.import_module("config").S, "closed", ["127.0.0.1:9000", "/.private"])
    guard = importlib.reload(importlib.import_module("guard"))
    assert guard.refused("WebFetch", {"url": "http://127.0.0.1:9000/api"}) and guard.refused("Read", {"file_path": "C:\\me\\.private\\a.db"})
    home = desk.module.HOME
    for bad in (home / "desk.db", home / "rules.md", "/x/.env", "C:\\me\\.env.local", "/y/door.key"):
        assert guard.refused("Read", {"file_path": str(bad)}), bad
    assert guard.refused("Read", {"file_path": "/x/app.py"}) is None and guard.refused("mcp__desk__look", {}) is None


def test_join_keeps_what_was_there(desk, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    f = tmp_path / ".gemini/config/mcp_config.json"
    f.parent.mkdir(parents=True)
    f.write_text('{"mcpServers": {"other": {"command": "x"}}, "more": 1}')
    desk.module.agents.join("antigravity")
    got = json.loads(f.read_text())
    assert got["more"] == 1 and got["mcpServers"]["other"] == {"command": "x"} and got["mcpServers"]["desk"]["args"][-1] == "antigravity"
    may = tmp_path / ".gemini/antigravity-cli/settings.json"
    may.write_text('{"permissions": {"deny": ["command(rm)"], "allow": ["command(git)"]}, "theme": "dark"}')
    desk.module.agents.join("antigravity"), desk.module.agents.join("antigravity")
    assert json.loads(may.read_text()) == {"permissions": {"deny": ["command(rm)"], "allow": ["command(git)", "mcp(desk/*)"]}, "theme": "dark"}   # only the desk's own tools, once
    desk.module.agents.join("claude")
    assert desk.log()[-1]["args"][:5] == ["mcp", "add", "--scope", "user", "desk"]


def test_antigravity_starts_here_as_soon_as_its_program_is_there(desk, monkeypatch, tmp_path):
    ag = desk.module.agents
    monkeypatch.setattr(ag, "WIN", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert not ag.runs_here("antigravity")
    (tmp_path / "local/agy/bin").mkdir(parents=True)
    (tmp_path / "local/agy/bin/agy.exe").write_text("")   # its installer does not always say where it is
    assert ag.runs_here("antigravity") and ag.program("agy") == [str(tmp_path / "local/agy/bin/agy.exe")]
    got = {"session": ""}
    ag._antigravity('{"conversation_id": "c1", "status": "CANCELED", "response": "half"}', got)
    assert got["done"] is False and got["session"] == "c1"


@pytest.mark.skipif(not (HERE / "door.py").exists(), reason="this desk uses another relay")
def test_the_relay_hands_over_and_keeps_nothing(desk, monkeypatch):
    env = {**os.environ, "DOOR_KEY_SHA256": hashlib.sha256(desk.door_key.encode()).hexdigest(), "PORT": str(PORT + 2), "DOOR_AGENT_WAIT": "3", "DOOR_PC_WAIT": "1"}
    door = subprocess.Popen([sys.executable, str(HERE / "door.py")], env=env, stdout=subprocess.PIPE, text=True)
    try:
        assert door.stdout.readline().strip() == "The door is open."

        def ask(path, body, key=desk.door_key):
            try:
                with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT + 2}" + path, json.dumps(body).encode(), {"Authorization": f"Bearer {key}"}), timeout=10) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                return e.code, None
        call = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "look", "arguments": {}}}
        assert "is off or the desk is closed" in ask("/desk", call)[1]["error"]["message"]
        assert ask("/desk", call, "wrong")[0] == 401 and ask("/desk-pc/answer/" + "0" * 16, {}, "wrong")[0] == 401 and ask("/nope", {})[0] == 404 and ask("/desk-status/bad", {})[0] == 404
        monkeypatch.setattr(desk.module, "DOOR", f"http://127.0.0.1:{PORT + 2}/desk")
        threading.Thread(target=desk.door, daemon=True).start()
        until(lambda: desk.door_ok)
        assert "cards" in ask("/desk", call)[1]["result"]["content"][0]["text"] and ask("/desk/antigravity", {"jsonrpc": "2.0", "method": "notifications/initialized"})[0] == 202
        assert float(desk.kv("muse-seen")) > 0
        a = desk.start_work("the owner", "x", go=False)
        assert ask("/desk-status/" + desk.code(a), {"state": "waiting", "note": "Blue or red?"}, "none needed")[0] == 200
        until(lambda: desk.card(a)["note"] == "Blue or red?")
    finally:
        door.kill()


def test_the_ticker_runs_until_the_next_word(tmp_path):
    got = []

    class Door(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()
    door = HTTPServer(("127.0.0.1", PORT + 2), Door)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    env = {**os.environ, "TMPDIR": str(tmp_path), "AGENT_DESK_STATUS": f"http://127.0.0.1:{PORT + 2}/", "AGENT_DESK_EVERY": "0.2", "AGENT_DESK_CODE": str(tmp_path / "none"), "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_1", "GIT_DIR": str(tmp_path / "no")}
    run = lambda state: subprocess.run([sys.executable, str(HERE / "tell.py"), state, THREAD, "A title", "A note", "abcdef-code"], env=env, capture_output=True, text=True, timeout=20).stdout  # noqa: E731
    try:
        assert run("working") == "The desk has it.\n"
        until(lambda: len(got) >= 3)
        assert got[0] == ("/abcdef-code", {"state": "working", "thread": THREAD, "title": "A title", "note": "A note", "session": "cse_1", "beat": 0, "at": got[0][1]["at"]}) and got[2][1]["beat"] > 0 and got[2][1]["at"] == got[0][1]["at"]
        run("start:codex")
        assert any(g[1].get("start") == "codex" for g in got)
        run("done")
        n = len(got)
        time.sleep(0.8)
        assert len(got) == n and got[-1][1]["state"] == "done"
    finally:
        door.shutdown()
        door.server_close()


def test_git_gives_away_a_thread_that_forgot_to_say_it_works(tmp_path):
    got, git = [], lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@b.c", *a], env=env, check=True, capture_output=True, timeout=20)   # noqa: E731

    class Door(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
    door = HTTPServer(("127.0.0.1", 0), Door)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    repo, code, tmp = tmp_path / "repo", tmp_path / "desk.code", tmp_path / "tmp"
    repo.mkdir(), tmp.mkdir(), code.write_text(CODE)
    (repo / "tell.py").write_bytes((HERE / "tell.py").read_bytes())
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "TMPDIR": str(tmp), "AGENT_DESK_STATUS": f"http://127.0.0.1:{door.server_port}/", "AGENT_DESK_CODE": str(code),
           "AGENT_DESK_EVERY": "0.2", "AGENT_DESK_SETTLE": "1", "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    run = lambda *a, **e: subprocess.run([sys.executable, str(repo / "tell.py"), *a], env={**env, **e}, capture_output=True, text=True, timeout=20).stdout  # noqa: E731
    commit = lambda: (Path(tmp / "agent-desk-git").unlink(missing_ok=True), git("commit", "-q", "--allow-empty", "-m", "x"))   # noqa: E731
    try:
        git("init", "-q")
        assert "first run it again with: working" in run("waiting", THREAD, "A title", "Red | Blue?")
        hook = repo / ".git" / "hooks" / "reference-transaction"
        assert os.access(hook, os.X_OK)
        commit()   # tidying up right after its word
        time.sleep(0.6)
        assert len(got) == 1
        time.sleep(1)
        commit()
        until(lambda: len(got) >= 3)
        assert got[-1]["state"] == "waiting" and got[-1]["beat"] > 0 and got[-1]["at"] == got[0]["at"]   # still a question, and it works
        run("done", THREAD, "A title", "All done")
        n = len(got)
        time.sleep(1.2)
        assert len(got) == n
        commit()   # new work after its last reply
        until(lambda: len(got) >= n + 2)
        assert (got[-1]["state"], got[-1]["note"], got[-1]["title"]) == ("working", "It works on this again.", "A title")
        run("waiting", THREAD, "A title", "Ok?")
        # the next thread that speaks says the others' last word again, not its own
        (tmp_path / "desk-waiting" / "retold").unlink()
        n = len(got)
        run("done", THREAD + "2", "Other", "Ok")
        again = [g for g in got[n:] if g["thread"] == THREAD]
        assert [g["note"] for g in again] == ["Ok?"] and "beat" not in again[0]
        # a hook that is already there stays, and the owner's own computer gets none
        hook.write_text("mine")
        run("done", THREAD, "A title", "Ok")
        assert hook.read_text() == "mine"
        hook.unlink()
        run("done", THREAD, "A title", "Ok", CLAUDE_CODE_REMOTE_SESSION_ID="")
        assert not hook.exists()
    finally:
        run("done", THREAD, "A title", "Ok")
        door.shutdown()
        door.server_close()


def test_a_long_day_does_not_end_the_ticker_while_git_is_used(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(HERE))
    tell_ = __import__("tell")
    last, sent_ = tmp_path / "last", []
    last.write_text("1")
    for k, v in {"MOST_S": 0, "EVERY_S": 0, "GIT": tmp_path / "git", "CODE": tmp_path / "none", "send": lambda c, w: (sent_.append(w), len(sent_) > 2 and last.write_text("2"))}.items():
        monkeypatch.setattr(tell_, k, v)
    tell_.tick("c", {"thread": THREAD}, last, "1")
    assert not sent_   # over, and no git
    (tmp_path / "git").touch()
    tell_.tick("c", {"thread": THREAD}, last, "1")
    assert len(sent_) == 3


def test_nothing_private_in_the_code():
    for f in HERE.rglob("*"):
        if f.is_file() and f.suffix in (".py", ".html", ".md", ".ps1", ".json", ".yml") and ".git" not in f.parts and f.name != "settings.json":
            t = f.read_text(encoding="utf-8")
            assert not re.search(r"sk-ant-(?!test)[\w]{8}|trig_0\w{10}|chan_0[2-9]\w{8}|[A-Z]:\\+Users\\+(?!me\b)\w", t), f


FAKE_EAR = """import json, sys
while head := sys.stdin.buffer.readline():
    ask = json.loads(head)
    sound = sys.stdin.buffer.read(ask["bytes"])
    if sound == b"crash!":
        sys.exit(1)
    print(json.dumps({"text": f"{len(sound)}{' new' * ask['new']}{' end' * ask['end']}" if sound else ""}), flush=True)
"""


def press(d, path, body, key=None):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", body, {"X-Desk": d.page_key if key is None else key})
    try:
        with urllib.request.urlopen(r, timeout=20) as got:
            return got.status, json.loads(got.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_talk_writes_down_and_starts_a_job(desk, tmp_path):
    (tmp_path / "ear.py").write_text(FAKE_EAR)
    desk.ear.cmd = [sys.executable, str(tmp_path / "ear.py")]
    assert press(desk, "/api/hear", b"") == (200, {"text": ""})   # wakes it
    ear = desk.ear.p
    assert press(desk, "/api/hear?new=1", b"\n\0\n\0") == (200, {"text": "4 new"})
    assert desk.ear.p is ear                                            # the same one, its model is loaded once
    assert press(desk, "/api/hear?end=1", b"\0\0", "wrong")[0] == 403   # only the desk's own page
    assert press(desk, "/api/hear?", b"crash!")[0] == 400
    assert press(desk, "/api/hear?&end=1", b"\0\0") == (200, {"text": "2 end"})   # it comes back by itself
    ear = desk.ear.p
    desk.ear.rest(ear)
    assert ear.poll() is not None and desk.ear.p is None                # nobody talks: its memory is free again

    assert press(desk, "/api/start", json.dumps({"text": "Okay, so um, can you make the export faster? It takes forever.", "agent": "codex"}).encode())[0] == 200
    c = desk.q("select * from cards order by rowid desc limit 1")[0]
    assert (c["title"], c["agent"], c["by"]) == ("Make the export faster", "codex", desk.module.OWNER)
    assert "It takes forever." in c["brief"] and "said out loud" in c["brief"]
    assert press(desk, "/api/start", b'{"text": "  ", "agent": "codex"}')[0] == 400


def test_a_said_job_gets_a_short_name(desk):
    for said, name in {"Codex, review the login page.": "Review the login page", "Codex can you check the prices": "Check the prices", "Ask Codex to check the prices": "Check the prices", "fix it": "Fix it",
                       "Muse is broken, fix it.": "Muse is broken, fix it", "Okay.": "Okay"}.items():
        assert desk.module.short_title(said) == name
