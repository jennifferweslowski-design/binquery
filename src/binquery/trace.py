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


def candidates(index, q):
    """Keep the best and best distant alternative for each view and rate."""
    for view, source in index.items():
        sim = np.einsum("ij,kj->ik", q, source)
        for rate in (1., .8, 1.25):
            offsets = np.rint(np.arange(len(q))*rate).astype(int)
            count = len(source) - max(offsets[-1], int(np.ceil(len(q)*rate))-1)
            if count <= 0:
                continue
            scores = np.mean([line[j:j+count] for line, j in zip(sim, offsets)], axis=0)
            for _ in range(2):
                pos = int(scores.argmax())
                if scores[pos] < .90:
                    break
                yield float(scores[pos]), pos, rate, view
                scores[max(0, pos-10):pos+11] = -2


def search(library, frames):
    query = describe(frames)
    for start in range(0, len(query), 10):
        q = query[start:start+10]
        times = (start/10, (start+len(q))/10)
        hits = [] if len(q) < 5 else [
            (*hit, path) for path, index in library.items() for hit in candidates(index, q)
        ]
        if not hits:
            yield ("", *times, "too_short" if len(q) < 5 else "unmatched", "", "", "", "", "")
            continue
        hits.sort(key=lambda h: -h[0])
        score, pos, rate, view, path = hits[0]
        ambiguous = any(score-s < .005 and (other != path or abs(j-pos) > 10)
                        for s, j, _, _, other in hits[1:])
        if ambiguous:
            # Compare longer runs without forcing a match across a cut.
            # Only promote a context winner if this window also agrees.
            choices = []
            for left, right in ((20, 20), (0, 30), (30, 0)):
                a, b = max(0, start-left), min(len(query), start+len(q)+right)
                if b-a < 30:
                    continue
                runs = sorted(((*hit, f) for f, idx in library.items()
                               for hit in candidates(idx, query[a:b])), reverse=True)
                if not runs:
                    continue
                top, j, speed, mode, f = runs[0]
                if top < .97 or any(top-s < .0005 and (g != f or abs(k-j) > 10)
                                    for s, k, _, _, g in runs[1:]):
                    continue
                origin = j + round((start-a)*speed)
                indices = origin + np.rint(np.arange(len(q))*speed).astype(int)
                video = library[f][mode]
                if indices[-1] >= len(video) or origin+len(q)*speed > len(video):
                    continue
                local = float(np.sum(q * video[indices], axis=1).mean())
                if local >= .90 and local >= score-.005:
                    choices.append((top, local, origin, speed, mode, f))
            if choices:
                _, score, pos, rate, view, path = max(choices)
                ambiguous = any(f != path or abs(j-pos) > 10 for _, _, j, _, _, f in choices)
        if ambiguous:
            yield ("", *times, "ambiguous", "", "", "", "", round(score, 4))
        else:
            yield (path, *times, "review", pos/10, (pos+len(q)*rate)/10, rate, view, round(score, 4))


def windows(index, frames):
    for row in search({"single": index}, frames):
        yield row[1:]


def sources(names):
    paths = {}
    for name in names:
        p = Path(name).expanduser()
        if p.is_dir():
            paths.update((f.resolve(), None) for f in sorted(p.rglob("*"))
                         if f.is_file() and f.suffix.lower() in {".mov", ".mp4", ".mkv", ".m4v"})
        else:
            paths[p.resolve()] = None
    if not paths:
        raise ValueError("No source videos found")
    return paths


def run(args):
    try:
        out = Path(args.out).expanduser()
        timeline = Path(args.timeline).expanduser() if args.timeline else None
        if timeline:
            if timeline.suffix.lower() != ".otio" or timeline.resolve() == out.resolve():
                raise ValueError("Use a separate .otio file")
            from .trace_otio import export
        for target in (out, timeline):
            if target and (target.exists() or not target.parent.is_dir()):
                raise ValueError(f"Expected a new file in an existing directory: {target}")
        paths = sources(args.source)
        refs = [Path(name).expanduser().resolve() for name in args.reference]
        if any(ref in paths for ref in refs):
            raise ValueError("Keep reference files outside the source set")
        library = {p: build(decode(p)) for p in paths}
        rows = [(source, ref, *r) for ref in refs for source, *r in search(library, decode(ref))]
        data = export(rows) if timeline else None
        with out.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["source", "reference", "in_s", "out_s", "status",
                             "source_in_s", "source_out_s", "rate_hint", "view", "similarity"])
            writer.writerows(rows)
        if timeline:
            with timeline.open("x", encoding="utf8") as f:
                f.write(data)
        print(f"{len(rows)} windows -> {out}")
        return 0
    except (ValueError, OSError, subprocess.CalledProcessError, ImportError) as exc:
        print(exc, file=sys.stderr)
        return 2
