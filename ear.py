"""Writes down what the owner says to the desk. On this computer only: the sound is never saved and never sent anywhere.

It needs `pip install faster-whisper` (free; the first use loads its model once, about 480 MB). Without it the desk shows no Talk button.
A program of its own, so it can run at low priority next to a game, and all its memory comes back when nobody talks: server.py starts and stops it.
In: one line {"bytes": n, "before": "the words so far"}, then n bytes of sound (16 bit, 16000 a second, one channel). Out: one line {"text": "..."}.
"""
import json
import os
import sys

MODEL = "small.en"   # shortcut: English only, "small" when someone needs another language


def main():
    out, sys.stdout = sys.stdout, sys.stderr or open(os.devnull, "w")   # nothing a library prints gets between the lines
    import numpy as np
    from faster_whisper import WhisperModel
    how = {"device": "cpu", "compute_type": "int8", "cpu_threads": 4}
    try:
        model = WhisperModel(MODEL, local_files_only=True, **how)
    except Exception:   # not on this computer yet
        model = WhisperModel(MODEL, **how)
    names = sys.argv[1] if len(sys.argv) > 1 else ""
    while head := sys.stdin.buffer.readline():
        ask = json.loads(head)
        sound = np.frombuffer(sys.stdin.buffer.read(ask["bytes"]), np.int16).astype(np.float32) / 32768
        said = ""
        if len(sound):
            # the names go in as words it already "heard", so Codex does not come out as "codecs"
            parts, _ = model.transcribe(sound, language="en", beam_size=2, vad_filter=True, condition_on_previous_text=False, initial_prompt=f"{names}. {ask.get('before', '')[-200:]}")
            said = " ".join(p.text.strip() for p in parts if p.no_speech_prob < 0.6)
        out.write(json.dumps({"text": said}) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
