"""The hard stop in front of the debate's tools (a Claude Code PreToolUse hook): exit 2 = refused, the words go back to Claude.
It can only read (no shell, no edits), so this only keeps the files with keys and the desk's own files closed."""
import json
import re
import sys

import config

RULES = [
    (rf"(127\.0\.0\.1|localhost):{config.PORT}|{re.escape("/".join(config.HOME.parts[-2:]))}|desk\.db|(door|project|helper)\.key", "The desk's own files stay closed. Use your desk tools."),
    (r"(^|[\\/\s\"'=])\.env(?!\.example)(\.\w+)?\b|\.credentials\.json", "Files with keys stay closed."),
    *((re.escape(place), "That place stays closed.") for place in config.S["closed"]),
]


def refused(tool: str, args: dict) -> str | None:
    if tool.startswith("mcp__desk"):
        return None
    text = " ".join(str(args.get(k) or "") for k in ("file_path", "path", "glob", "url")).replace("\\", "/")   # the place, not the words looked for
    return next((say for look, say in RULES if re.search(look, text, re.I)), None)


if __name__ == "__main__":
    ask = json.loads(sys.stdin.buffer.read())
    why = refused(ask.get("tool_name", ""), ask.get("tool_input") or {})
    if why:
        print(why, file=sys.stderr)
        sys.exit(2)
