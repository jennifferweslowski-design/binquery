"""Optional Qt smoke test. No display, media, network, or model required."""
import csv
import os

import pytest


def test_review_selection(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from binquery import gui, trace_otio
    import opentimelineio as otio

    app = gui.QApplication.instance() or gui.QApplication([])
    monkeypatch.setattr(gui.Monitor, "load", lambda *args: None)
    monkeypatch.setattr(trace_otio, "probe", lambda _: (30, 120))
    window = gui.Studio()
    window.output = tmp_path / "input.csv"
    with window.output.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow("source reference in_s out_s status source_in_s source_out_s rate_hint view similarity".split())
        writer.writerow(["", "ref", 0, 1, "ambiguous", "", "", "", "", .99])
        for i in (1, 2):
            writer.writerow([tmp_path / "a.mov", "ref", i, i+1, "review", i, i+1, 1, "full", .99])
    window.done(0, gui.QProcess.NormalExit)
    assert not window.otio.isEnabled()
    window.table.item(1, 0).setCheckState(gui.CHECK)
    window.only.click()
    assert window.table.isRowHidden(0) and window.selected() == [1]
    path = tmp_path / "out.otio"
    window.write(path, "otio")
    assert len(otio.adapters.read_from_file(str(path)).tracks[0]) == 1
    with pytest.raises(FileExistsError):
        window.write(path, "otio")
    window.clear()
    assert not window.otio.isEnabled()
    window.close()
    app.processEvents()
