import numpy as np
import pytest

from binquery.cli import main
from binquery.trace import build, windows


def footage(seed):
    cells = np.random.default_rng(seed).integers(0, 180, (90, 9, 16), dtype=np.uint8)
    return cells.repeat(5, axis=1).repeat(5, axis=2)


@pytest.mark.parametrize("rate", [1., .8, 1.25])
def test_trace(rate):
    x = footage(41)
    q = x[30 + np.rint(rate*np.arange(10)).astype(int)] + 25
    row, = windows(build(x), q)
    assert row[2:6] == ("review", 3., 3.+rate, rate)


def test_abstain():
    index = build(footage(41))
    q = footage(23)[:23]
    q[:10] = 0
    assert [r[2] for r in windows(index, q)] == ["unmatched", "unmatched", "too_short"]


def test_never_overwrite(tmp_path):
    path = tmp_path / "out.csv"
    path.write_text("keep")
    assert main(["trace", "--source", "a", "--reference", "b", "--out", str(path)]) == 2
    assert path.read_text() == "keep"


def test_duplicates_are_not_auto_selected():
    from binquery.trace import search
    x = footage(8)
    for library in ({"a": build(x), "b": build(x)}, {"a": build(np.concatenate([x, x]))}):
        assert all(r[3] == "ambiguous" and not r[0] for r in search(library, x))


def test_multifile_timeline(tmp_path, monkeypatch):
    import csv
    import opentimelineio as otio
    from binquery import trace, trace_otio
    folder = tmp_path / "footage"
    folder.mkdir()
    a, b = folder / "a.mp4", folder / "b.mov"
    ref = tmp_path / "ref.mp4"
    for path in (a, b, ref):
        path.touch()
    x, y = footage(1), footage(2)
    data = {a: x, b: y, ref: np.concatenate([y[20:30], x[30:40], footage(3)[:10]])}
    monkeypatch.setattr(trace, "decode", data.__getitem__)
    monkeypatch.setattr(trace_otio, "probe", lambda p: (30, 270))
    out, reel = tmp_path / "review.csv", tmp_path / "test.otio"
    assert main(["trace", "--source", str(folder), "--reference", str(ref),
                 "--out", str(out), "--timeline", str(reel)]) == 0
    with out.open(encoding="utf-8-sig") as f:
        assert [r["status"] for r in csv.DictReader(f)] == ["review", "review", "unmatched"]
    clips = list(otio.adapters.read_from_file(str(reel)).tracks[0])
    assert [c.media_reference.target_url for c in clips] == [b.as_uri(), a.as_uri()]
    assert [c.source_range.start_time.value for c in clips] == [60, 90]
    assert all(c.duration().value == 30 for c in clips)
