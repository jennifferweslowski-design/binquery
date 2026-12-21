"""Video-only native-speed selects for zero-based, constant-rate media."""
import subprocess
from fractions import Fraction

import opentimelineio as otio


def probe(path):
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
        "-show_entries", "stream=avg_frame_rate,r_frame_rate,duration", "-of", "default=nw=1",
        str(path)], text=True)
    info = dict(line.split("=", 1) for line in raw.splitlines())
    if info["avg_frame_rate"] != info["r_frame_rate"] or info["avg_frame_rate"] == "0/0":
        raise ValueError(f"Need a constant frame rate for export: {path}")
    fps = float(Fraction(info["avg_frame_rate"]))
    return fps, round(float(info["duration"]) * fps)


def export(rows):
    timeline = otio.schema.Timeline(name="BinQuery selects")
    track = otio.schema.Track(name="Review", kind=otio.schema.TrackKind.Video)
    timeline.tracks.append(track)
    media = {}
    rt = otio.opentime.RationalTime
    span = otio.opentime.TimeRange
    for path, ref, t, _, status, a, b, *_ in rows:
        if status != "review":
            continue
        if path not in media:
            media[path] = probe(path)
        fps, length = media[path]
        start, end = round(a*fps), min(length, round(b*fps))
        if not 0 <= start < end:
            raise ValueError(f"Invalid source range: {path}")
        link = otio.schema.ExternalReference(
            target_url=path.as_uri(), available_range=span(rt(0, fps), rt(length, fps)))
        track.append(otio.schema.Clip(
            name=f"{ref.name} @ {t:.1f}s", media_reference=link,
            source_range=span(rt(start, fps), rt(end-start, fps))))
    return otio.adapters.write_to_string(timeline, adapter_name="otio_json")
