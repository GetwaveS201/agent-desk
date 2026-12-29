"""How an agent on this computer joins the desk: a tiny MCP server (stdio) that hands every message to the running desk.

    python bridge.py <agent>        the agent's own name: claude, codex, muse, antigravity, or any other

`python server.py --join claude` (or codex, muse, antigravity) writes this into that agent's own settings for you.
"""
import json
import os
import sys
import urllib.error
import urllib.request

import config


def main():
    agent = sys.argv[1]
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        if not line.strip():
            continue
        ask = json.loads(line)
        try:
            r = urllib.request.Request(f"http://127.0.0.1:{config.PORT}/mcp/{agent}", line.encode(), {
                "Authorization": f"Bearer {config.key('helper')}", "Content-Type": "application/json", "X-Card": os.environ.get("AGENT_DESK_CARD", "")})
            with urllib.request.urlopen(r, timeout=120) as f:
                out = f.read().decode()
        except urllib.error.HTTPError as e:
            out = json.dumps({"jsonrpc": "2.0", "id": ask.get("id"), "error": {"code": -32000, "message": f"The desk said no ({e.code})."}})
        except OSError:
            out = json.dumps({"jsonrpc": "2.0", "id": ask.get("id"), "error": {"code": -32000, "message": f"{config.APP} is closed. Ask {config.OWNER} to open it."}})
        if out.strip() and "id" in ask:
            print(out, flush=True)


if __name__ == "__main__":
    main()
