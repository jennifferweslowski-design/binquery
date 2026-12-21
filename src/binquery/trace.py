"""Local approximate reference matching, in seconds from first frame."""
import csv
import subprocess
import sys
from pathlib import Path

import numpy as np


def decode(path):
    if not path.is_file():
        raise ValueError(f"Expected a local file: {path}")
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
        "-protocol_whitelist", "file", "-i", str(path.resolve()), "-map", "0:v:0",
        "-vf", "fps=10,scale=80:45:flags=area,format=gray", "-f", "rawvideo", "-"
    ])
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 45, 80)
    if len(frames) < 10:
        raise ValueError(f"Need one second or more: {path}")
    return frames


def describe(x):
    cells = x.reshape(len(x), 9, x.shape[1]//9, 16, -1)
    v = cells.mean((2, 4), dtype=np.float32).reshape(len(x), -1)
    v -= v.mean(1, keepdims=True)
    norm = np.linalg.norm(v, axis=1, keepdims=True)
    return np.divide(v, norm, out=np.zeros_like(v), where=norm >= 60)


def build(x):
    return {"full": describe(x), "center80": describe(x[:, 4:40, 8:72])}


def locate(index, q):
    best = (-1., None, None, None)
    for view, source in index.items():
        sim = np.einsum("ij,kj->ik", q, source)
        for rate in (1., .8, 1.25):
            offsets = np.rint(np.arange(len(q))*rate).astype(int)
            count = len(source) - max(offsets[-1], int(np.ceil(len(q)*rate))-1)
            if count <= 0:
                continue
            scores = np.mean([line[j:j+count] for line, j in zip(sim, offsets)], axis=0)
            pos = int(scores.argmax())
            if scores[pos] > best[0]:
                best = (float(scores[pos]), pos, rate, view)
    return best


def windows(index, frames):
    query = describe(frames)
    for start in range(0, len(query), 10):
        q = query[start:start+10]
        times = (start/10, (start+len(q))/10)
        if len(q) < 5:
            yield (*times, "too_short", "", "", "", "", "")
            continue
        score, pos, rate, view = locate(index, q)
        if score < .90:
            yield (*times, "unmatched", "", "", "", "", round(score, 4))
        else:
            yield (*times, "review", pos/10, (pos+len(q)*rate)/10, rate, view, round(score, 4))


def run(args):
    try:
        out = Path(args.out).expanduser()
        if out.exists():
            raise ValueError(f"Output already exists: {out}")
        src = Path(args.source).expanduser().resolve()
        index = build(decode(src))
        rows = []
        for name in args.reference:
            ref = Path(name).expanduser().resolve()
            rows.extend((str(src), str(ref), *r) for r in windows(index, decode(ref)))
        with out.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["source", "reference", "in_s", "out_s", "status",
                             "source_in_s", "source_out_s", "rate_hint", "view", "similarity"])
            writer.writerows(rows)
        print(f"{len(rows)} windows -> {out}")
        return 0
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        return 2
