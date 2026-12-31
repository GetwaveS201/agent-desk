"""Writes down what the owner says to the desk, word by word while they still talk. On this computer only: the sound is never saved and never sent anywhere.

A program of its own, so its memory comes back when nobody talks: server.py starts and stops it. The first time it gets what it needs into its own folder (about 900 MB, once).
In: one line {"bytes": n, "new": true when a talk begins, "end": true with its last piece}, then n bytes of sound (16 bit, 16000 a second, one channel). Out: one line {"text": "the new words"}.
What it wrote stays as it is: it only adds, so the owner can fix a word above while they go on.
"""
import array
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

PROGRAM = "2.0.4"   # sherpa-onnx, free and open
FROM = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
# shortcut: English only, another one of these when someone needs another language
MODELS = [("sherpa-onnx-nemotron-speech-streaming-en-0.6b-160ms-int8-2026-04-25", "0ae73a41cd51599dc7cac9ac083d9d35de53d762ca45923505fde47a3751814b"),   # each word at once
          ("sherpa-onnx-nemotron-speech-streaming-en-0.6b-560ms-int8-2026-04-25", "78e2b79fcf7271553a74402a76b771b09ea40117a39566a79f52235b23db6358")]   # as good, a few words at a time, a third of the work: next to a game
RATE = 16000


def program(home: Path):
    sys.path.insert(0, str(home / f"lib-{PROGRAM}"))
    try:
        import sherpa_onnx
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--target", sys.path[0], f"sherpa-onnx=={PROGRAM}", f"sherpa-onnx-core=={PROGRAM}"], check=True, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
        importlib.invalidate_caches()   # the folder was not there a moment ago
        import sherpa_onnx
    return sherpa_onnx


def model(home: Path, name: str, sha: str) -> Path:
    if (home / name).exists():
        return home / name
    for old in home.glob("new-*"):   # stopped halfway
        shutil.rmtree(old, ignore_errors=True)
    new = home / f"new-{os.getpid()}"
    new.mkdir(parents=True)
    seen = hashlib.sha256()
    with urllib.request.urlopen(f"{FROM}{name}.tar.bz2", timeout=60) as r, (new / "tar").open("wb") as f:
        while part := r.read(1 << 20):
            seen.update(part)
            f.write(part)
    if seen.hexdigest() != sha:
        raise SystemExit("the speech model did not come in right")
    with tarfile.open(new / "tar") as t:
        t.extractall(new, filter="data")
    (new / name).rename(home / name)
    shutil.rmtree(new, ignore_errors=True)
    return home / name


class Ear:
    def __init__(self, sherpa, at: Path):
        self.at = at
        part = {k: str(next(at.glob(k + "*.onnx"))) for k in ("encoder", "decoder", "joiner")}
        self.reads = sherpa.OnlineRecognizer.from_transducer(tokens=str(at / "tokens.txt"), num_threads=4, sample_rate=RATE, feature_dim=80, decoding_method="greedy_search", **part)
        self.fresh()

    def fresh(self):
        self.talk, self.old = self.reads.create_stream(), ""

    def hear(self, sound: list, end=False) -> str:
        """-> only the words that are new."""
        if sound or end and self.old:
            self.talk.accept_waveform(RATE, sound + [0.0] * (RATE * 2 // 3 if end else 0))   # a little quiet, so the last word is whole
        if end:
            self.talk.input_finished()
        while self.reads.is_ready(self.talk):
            self.reads.decode_stream(self.talk)
        all_ = self.reads.get_result(self.talk)
        new, self.old = all_[len(self.old):], all_
        if end:
            self.fresh()
        return new

    def keeps_up(self) -> bool:
        """Can this computer write as fast as somebody talks, with all else that runs on it now?"""
        self.hear([0.0] * (RATE // 2))   # the first one is always slow
        at = time.perf_counter()
        self.hear([0.0] * RATE)
        self.fresh()
        return time.perf_counter() - at < 0.7


def pick(sherpa, home: Path, ear=None) -> Ear:
    """The best model this computer keeps up with right now. ear: the one that is loaded."""
    for m in MODELS:
        at = model(home, *m)
        ear = ear if ear and ear.at == at else Ear(sherpa, at)
        if ear.keeps_up():
            break
    return ear


def main():
    out, sys.stdout = sys.stdout, sys.stderr or open(os.devnull, "w")   # nothing a library prints gets between the lines
    home = Path(sys.argv[1])
    sherpa = program(home)
    for m in MODELS:
        model(home, *m)   # all of them now, so a later change never waits for one
    ear, picked = pick(sherpa, home), time.time()
    while head := sys.stdin.buffer.readline():
        ask = json.loads(head)
        if not ask["bytes"] and not ask.get("new") and not ask.get("end") and time.time() - picked > 300:   # only called to get ready: a game may have started, or ended
            ear, picked = pick(sherpa, home, ear), time.time()
        if ask.get("new"):
            ear.fresh()
        sound = array.array("h", sys.stdin.buffer.read(ask["bytes"]))
        out.write(json.dumps({"text": ear.hear([x / 32768 for x in sound], ask.get("end", False))}) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
