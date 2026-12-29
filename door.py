"""The relay: how an agent that lives in a cloud (the Muse app, a thread in a claude.ai project) reaches the desk on your computer, with no port open there.

Run this one file on any small host with an https address; the desk keeps asking it for mail. It hands messages over and nothing more: it keeps nothing on disk
and does not look inside. You do not need it when all your agents run on your own computer.

    DOOR_KEY_SHA256=<python server.py --door-hash> PORT=8080 python door.py

    POST /desk  or  /desk/<agent>       a cloud agent (plain /desk is Muse)
    GET  /desk-pc/next                  the desk: the next message, or null after 25 s
    POST /desk-pc/answer/<id>           the desk: its answer
    POST /desk-status/<code>            a claude.ai thread: how it goes (the desk checks the code)

Cloud agents and the desk show the same key, made on your computer. Only its fingerprint is here, so a new key shuts the old one out.
"""
import collections
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY_SHA256 = os.environ.get("DOOR_KEY_SHA256", "")
MAX_BODY, MAX_WORD = 200_000, 8_000
PC_WAIT_S, AGENT_WAIT_S = float(os.environ.get("DOOR_PC_WAIT") or 25), float(os.environ.get("DOOR_AGENT_WAIT") or 40)
MAX_MAIL, MAX_NEWS = 20, 200

bell = threading.Condition()
mail: collections.deque = collections.deque()      # (id, agent, message) nobody took yet
answers: dict[str, object] = {}                    # id -> the desk's answer
waiting: dict[str, bool] = {}                      # id -> did the desk take it
news: dict[tuple, object] = {}                     # (code, thread) -> its latest word, until the desk takes it


class Door(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *a):
        pass

    def say(self, code, body=None):
        raw = b"" if code == 202 else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def known(self):
        key = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        return bool(KEY_SHA256) and hmac.compare_digest(hashlib.sha256(key.encode("utf-8", "replace")).hexdigest(), KEY_SHA256)

    def body(self, most):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 <= n <= most:
            self.close_connection = True
            raise ValueError("Too big.")
        return json.loads(self.rfile.read(n))

    def do_GET(self):
        if self.path == "/":
            return self.say(200, {"ok": True})
        if self.path != "/desk-pc/next":
            return self.say(405 if re.fullmatch(r"/desk(/[a-z0-9-]+)?", self.path) else 404, {"error": "Not here."})
        if not self.known():
            return self.say(401, {"error": "Wrong key."})
        with bell:
            bell.wait_for(lambda: mail or news, timeout=PC_WAIT_S)
            if news:
                key = next(iter(news))
                return self.say(200, {"status": key[0], "body": news.pop(key)})
            if mail:
                job, agent, msg = mail.popleft()
                waiting[job] = True
                return self.say(200, {"id": job, "agent": agent, "body": msg})
        self.say(200, None)

    def do_POST(self):
        status = re.fullmatch(r"/desk-status/([0-9a-f]{6}-[0-9a-f]{32})", self.path)
        agent = re.fullmatch(r"/desk(?:/([a-z][a-z0-9-]{1,20}))?", self.path)
        back = re.fullmatch(r"/desk-pc/answer/([0-9a-f]{16})", self.path)
        try:
            if status:   # no key: anyone can knock, so it only takes a small note, and the desk throws away one whose code it did not make
                m = self.body(MAX_WORD if self.headers.get("Content-Length") else 0)
                if not isinstance(m, dict):
                    return self.say(400, {"error": "Unreadable."})
                # a state replaces the thread's older one; a job it starts never does
                key = (status[1], str(m.get("thread"))[:100], secrets.token_hex(4) if m.get("start") else "")
                with bell:
                    news.pop(key, None)
                    if len(news) >= MAX_NEWS:
                        news.pop(next(iter(news)))
                    news[key] = m
                    bell.notify_all()
                return self.say(200, {"ok": True})
            if not agent and not back:
                self.close_connection = True
                return self.say(404, {"error": "Not here."})
            if not self.known():
                self.close_connection = True
                return self.say(401, {"error": "Wrong key."})
            m = self.body(MAX_BODY)
        except ValueError:
            return self.say(400, {"error": "Unreadable."})
        if back:
            with bell:
                there = back[1] in waiting
                if there:
                    answers[back[1]] = (m or {}).get("body")
                    bell.notify_all()
            return self.say(200, {"ok": there})
        job, end = secrets.token_hex(8), time.time() + AGENT_WAIT_S
        with bell:
            if len(mail) < MAX_MAIL:
                waiting[job] = False
                mail.append((job, agent[1] or "muse", m))
                bell.notify_all()
                bell.wait_for(lambda: job in answers, timeout=max(0, end - time.time()))
            took, got = waiting.pop(job, False), job in answers
            out = answers.pop(job, None)
            for x in [x for x in mail if x[0] == job]:   # nobody waits for it any more, so it never starts work later
                mail.remove(x)
        if got:
            return self.say(200, out) if out is not None else self.say(202)
        say = "The desk has it and is still busy with it. Do not send it again; call look in a minute." if took else "The owner's computer is off or the desk is closed. Try again later."
        self.say(200, {"jsonrpc": "2.0", "id": m.get("id") if isinstance(m, dict) else None, "error": {"code": -32000, "message": say}})


if __name__ == "__main__":
    if not re.fullmatch(r"[0-9a-f]{64}", KEY_SHA256):
        raise SystemExit("Set DOOR_KEY_SHA256 first: python server.py --door-hash on your own computer prints it.")
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT") or 8080)), Door)
    server.daemon_threads = True
    print("The door is open.", flush=True)
    server.serve_forever()
