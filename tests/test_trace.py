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
