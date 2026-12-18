import pytest

from binquery import cli


@pytest.mark.parametrize("missing", [None, "ffprobe", "ffmpeg", "open_clip", "cv2"])
def test_check(monkeypatch, capsys, missing):
    monkeypatch.setattr(cli.shutil, "which", lambda name: None if name == missing else f"/bin/{name}")
    monkeypatch.setattr(cli, "find_spec", lambda name: None if name == missing else object())
    assert cli.main(["check"]) == (2 if missing else 0)
    output = capsys.readouterr().out
    assert "Python " in output
    if missing:
        assert f"{missing}: missing" in output
    else:
        assert "missing" not in output
