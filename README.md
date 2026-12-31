# Agent Desk

One screen over all your AI agents. **Claude, Codex, Muse, Antigravity, or any other one can start work for each other**, and you watch it all in three boxes: *Waiting for you*, *Working*, *Done*.

![The desk](docs/desk.png)

- **Talk to one agent, use them all.** Say to Claude: "have Codex write the tests, and let Muse try it like a customer." Each piece opens as its own thread. The results come back into Claude's thread by themselves.
- **It works both ways.** Codex can give work to Claude the same way, and so can every other agent.
- **Loops.** "When Codex ships a feature, Claude reviews it, Codex fixes it, Muse tries it." It runs every time, until you turn it off.
- **Talk.** Press one button and say what you want. It writes while you talk, and opens a job for the agent you name. Your voice stays on your computer.
- **Teams.** Give a hard goal. A group of agents tries ideas against each other, round after round, until it is good or you press Stop. You watch it live.
- **You press buttons.** A question shows up as a card with its answers on it. Money and deleting are always your own press.
- **It is yours.** It runs on your computer. No account, no tracking, nothing to install but Python. Your agents use the logins they already have.

## Start

You need [Python 3.12+](https://www.python.org/downloads/), git, and at least one agent: [Claude Code](https://code.claude.com/docs) (`npm install -g @anthropic-ai/claude-code`) or [Codex](https://developers.openai.com/codex) (`npm install -g @openai/codex`). Sign in to each one once.

```
git clone https://github.com/GetwaveS201/agent-desk
cd agent-desk
python3 server.py --open
```

On Windows it is `py -3.12 server.py --open`. To get an icon on your desktop and have it open when you sign in: `powershell -ExecutionPolicy Bypass -File install.ps1`.

Then press **Connect** under each agent (or run `python3 server.py --join`). Now start a **new** chat with any of them and say:

> Look at the desk. Give Codex this job: write tests for login.py.

### Talk instead of type

Put `"talk": true` in `settings.json` and start the desk again. Now there is a green **Talk** button. Press it and say what you want: the words show up **while you talk**. Check them, press **Start it**. Say "Codex, ..." first and Codex gets the job, else Claude.

Your computer writes the words down itself, with a free, open speech model (NVIDIA Nemotron, run by [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)). The desk gets it by itself the first time (about 900 MB), after that it needs no internet. The sound is never saved or sent. It uses about 700 MB of memory, and gives it back half an hour after your last word. When your computer is busy, like next to a game, it takes a lighter model by itself: just as good, a few words at a time. English only for now.

### Tell it where your code is

Copy `settings.example.json` to `settings.json` and name your folders. Agents may only work in these.

```json
{ "folders": { "shop": "~/code/shop" } }
```

In a git folder every job gets **its own copy on its own branch** (`desk/<card>`), so two agents never write over each other and your own files are not touched. When a piece is done, its work is merged into the copy of the job that asked for it. You merge the end result yourself, like any branch.

## The agents

| Agent | How it works here | Tested |
|---|---|---|
| **Claude** | Claude Code on your computer. Or: threads in a claude.ai project ([how](docs/claude-project.md)) | with the real program |
| **Codex** | the Codex CLI on your computer. Its threads also open in the Codex app | with the real program |
| **Muse** | Muse Code (`muse`) on your computer, or the Muse app through the [relay](#agents-in-a-cloud) | the app: giving work, yes; taking work only with a stand-in. Muse Code: written from its manual, only tested with a stand-in |
| **Antigravity** | the Antigravity CLI (`agy`, [get it](https://antigravity.google/docs/cli/install)) on your computer: jobs start at once. Without it, the Antigravity app picks its jobs up when you ask it to look at the desk | written from its manual, only tested with a stand-in |
| **Any other** | one line in `settings.json` | with a stand-in |

Something off with one of them? Please open an issue with what the card says.

**Add any other agent.** If it has a command that takes a job and prints an answer, that is enough:

```json
{ "agents": { "grok": { "name": "Grok", "run": ["grok", "-p", "{prompt}"] } } }
```

`{prompt}` is the job, `{file}` a file with the job in it, `{folder}` where it works, `{session}` an id for the thread. Add `"again"` with the command that goes on in the same thread. An agent with **no** command works too: give it the desk's tools (`python3 bridge.py <name>` is a normal MCP server) and it takes its jobs when it looks at the desk.

**What they may do.** Claude may change files in its copy but not run commands; Codex may do both inside its own sandbox. To change that, give other words for the command:

```json
{ "agents": { "claude": { "args": ["--permission-mode", "auto"] }, "codex": { "args": ["-s", "read-only"] } } }
```

## Loops

A loop is: *when this happens, do these steps, one agent after another.* You make one by saying it to any agent:

> Make a loop: when Codex finishes a feature, Claude reviews it, whoever made it fixes what was found, then Muse tries it like a customer. Go around until nobody finds a problem.

It shows up as a card. Press **Yes** and it is on.

| It starts when | Example |
|---|---|
| a job is finished (`card_done`), if you like only by some agents or about some words | Codex finishes a job about "feature" |
| a folder has a new commit (`commit`), also new things on `main` on GitHub (put the folder in `"origin"`) | anything lands on main |
| the clock says so (`every`) | every day: look for broken links |
| someone asks (`asked`) | "run the release check" |

Every step is your own words for any agent, up to 12 steps. Each one gets what started the loop and what the steps before it said. A step can send it around once more (`NEXT: again`) or end it early (`NEXT: stop`).

**They cannot run away.** Agents that start each other could go on forever and eat your plan. So: work made by a loop never starts a loop, a new loop is off until you press Yes, it goes around 3 times at most and starts 20 times a day at most (you can change both, up to 10 and 100), and all agents together start 40 jobs an hour at most (`per_hour`). At a limit it stops and asks you.

## Teams

For the things you can not just ask for once: *make our export feel instant*, *write an ad people send to their friends*. Press **Teams**, type the goal, drop in your skills and documents, press **Start the team**. You can also ask any agent to set one up, with files; it waits for your Yes.

![A team at work](docs/team.png)

What happens then, by itself:

1. **A lead** reads the goal and your files. It decides who is on the team, what "good" means as questions with a yes or a no, and who needs which file. For code it also writes a real test, and proves that the test runs on today's version.
2. **Scouts** look at what is really out there, and look again somewhere else when the team is stuck.
3. **Makers** each make one, all in a different way: from nothing, better than the best, two in one, or by breaking the rule everybody follows.
4. **A checker** who never saw how it was made answers the questions. Throwing one away takes two different agents.
5. **Voters** see the new one next to the best one and do not know which is which. Each looks twice, the other way around the second time; one who just likes the first one they read has no say. For code the measured number decides.
6. **A coach** writes down what worked, and the next round starts from that.

**It tests itself too.** Which agent, which maker, which kind of try and which way of working wins more often gets more turns. Every fourth round the best is held against the very first one, so a team that only pleases its own voters is found out.

**Your word counts most.** AI voters can agree with each other and still be wrong. Press *I like it* or *Not for me* on any result and say why: every agent reads it, a best one you do not like is not the best any more, and voters who disagree with you count less from then on. A minute of that is worth more than ten more rounds.

**Change anything while it runs.** Click an agent to see what it said, give it other words, another model, another file, or take it off. Files you drop in later go to whoever needs them. Stop and go on where it was, also after a restart.

**It watches your plan.** Cheap models do most of the turns. The desk reads how full your Claude and Codex plans are, and a team rests when one has used 80% of its 5 hours or 70% of its week (`"team": {"now": 80, "week": 70}`), so you have some left. You also pick its share: a little (3% of a week), normal (10%), a lot (25%), or until you stop it. It never spends money.

**For code** every maker gets its own copy of the folder, and yours stays as it is. The makers and the team's own test run commands on your computer in those copies, so only point a team at code you would run yourself. What wins is on a branch, `desk/<team>-<round>-<number>`. Read it before you merge it.

Every word the agents are told is in `team_words.py`. Want a team that thinks differently? Change it there.

## What it costs

The desk is free and calls no paid service. Your agents use **your own plans**, so more agents means your limits go faster. Keys like `OPENAI_API_KEY` are taken away from the agents it starts, so nothing is billed per use by surprise; `"keep_env": ["OPENAI_API_KEY"]` gives one back.

## Is it safe?

- It listens on this computer only (`127.0.0.1`), and the page opens only from the desk's own window.
- An agent can ask for work, but it can not say yes to money or deleting. A job with a price waits for your press.
- What one agent writes, another one reads. A bad web page could trick one agent into asking another for something silly. That is why each has its own copy of your code, its own sandbox, and no power to say yes for you. **Read a branch before you merge it.**
- The rules agents follow are in *My rules* on the page (`rules.md`). It is plain text for them, not a lock. The locks are the points above.
- Every agent is run the way its maker offers it for scripts, signed in as you. The desk never reads or shares a login. Check your plan's own rules for automatic use.

Your data stays in `~/.agent-desk`: the cards, your rules, the notes agents share, and the copies of your code. Delete that folder and it is all gone.

## Agents in a cloud

The Muse app and claude.ai threads can not reach your computer. The relay (`door.py`, one small file) is a mailbox between them: your desk asks it for mail, so no port is open at home. It keeps nothing.

1. `python3 server.py --door-hash` prints a fingerprint.
2. Run `door.py` on any host with https (there is a `Dockerfile`), with that fingerprint as `DOOR_KEY_SHA256`.
3. Put its address in `settings.json`: `"door": "https://your-host/desk"`, and restart the desk.
4. Press **Connect** under Muse. It gives you two things to paste.

The desk can not wake up the Muse app. Muse takes its jobs when it looks, so ask it to look every hour.

## Settings

Everything is in `settings.json`, all of it optional. `config.py` has the list, with one line about each. Other ways in: drop `{"title", "brief", "agent"}` as a `.json` file into `~/.agent-desk/inbox/`, or read `~/.agent-desk/board.md`. For tools of your own, point `"extra"` at a Python file with `tools(desk, role, tool)` and `call(desk, who, name, args)`.

## The code

Python's standard library and one web page, no build step.

| File | What is in it |
|---|---|
| `server.py` | the cards, handing work over, the tools agents get, the page's own calls |
| `agents.py` | how each agent is started and read, and the copies of your code |
| `loops.py` | loops and their limits |
| `ear.py`, `talk.js` | the Talk button |
| `teams.py`, `team_words.py` | teams, and every word they are told |
| `bridge.py` | the MCP server your agents connect to |
| `page.html`, `teams.js`, `teams.css` | the screen |
| `door.py`, `tell.py` | the relay, and the word a claude.ai thread sends |

Tests use stand-in agents, no AI and no money: `pip install pytest && pytest`.

MIT license. The font is [Lexend](https://www.lexend.com) (OFL). Not made or backed by Anthropic, OpenAI, Meta or Google; their names belong to them.
