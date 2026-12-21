"""Local reference review desktop, with optional Qt dependencies."""
import csv
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QProcess, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .trace_otio import export

LABELS = {"review": "可复核", "ambiguous": "有歧义", "unmatched": "未匹配", "too_short": "过短"}
CHECK = Qt.CheckState.Checked


class Drop(QPushButton):
    changed = Signal()

    def __init__(self, title, multiple):
        super().__init__(title)
        self.title, self.multiple, self.paths = title, multiple, []
        self.setAcceptDrops(True)
        self.setObjectName("drop")
        self.clicked.connect(self.pick)

    def pick(self):
        paths, _ = QFileDialog.getOpenFileNames(self, self.title, "", "视频 (*.mp4 *.mov *.mkv *.m4v)")
        if paths:
            self.assign(paths)

    def assign(self, paths):
        paths = list(dict.fromkeys(map(Path, paths)))
        if not self.multiple and (len(paths) != 1 or not paths[0].is_file()):
            QMessageBox.warning(self, "样片", "请选择一个样片文件。")
            return
        self.paths = paths
        label = paths[0].name if len(paths) == 1 else f"{len(paths)} 项素材"
        self.setText(label[:35])
        self.setToolTip("\n".join(map(str, paths)))
        self.changed.emit()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if urls and all(u.isLocalFile() for u in urls):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.assign([u.toLocalFile() for u in event.mimeData().urls()])
        event.acceptProposedAction()


class Monitor(QLabel):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(384, 216)
        self.setStyleSheet("background:#101217;border-radius:6px")
        self.job = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.show_frame)
        self.reset("等待选片")

    def reset(self, message):
        self.timer.stop()
        old, self.job = self.job, None
        if old:
            old.kill()
            old.waitForFinished(1500)
            old.deleteLater()
        self.frames = b""
        self.setText(message)

    def load(self, path, start, end):
        self.reset("正在读取…")
        proc = self.job = QProcess(self)
        duration = float(end)-float(start)
        proc.finished.connect(lambda code, _: self.ready(proc, code))
        proc.errorOccurred.connect(lambda _: self.setText("无法预览") if self.job is proc else None)
        proc.start("ffmpeg", ["-nostdin", "-v", "error", "-threads", "2",
                   "-protocol_whitelist", "file", "-ss", start, "-i", path,
                   "-t", str(duration), "-map", "0:v:0", "-vf",
                   "fps=12,scale=384:216:force_original_aspect_ratio=decrease,pad=384:216:(ow-iw)/2:(oh-ih)/2",
                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])

    def ready(self, proc, code):
        if proc is not self.job:
            return
        self.frames = bytes(proc.readAllStandardOutput())
        if code or len(self.frames) < 384*216*3:
            self.setText("无法解码该片段")
            return
        self.i = 0
        self.show_frame()
        self.timer.start(83)

    def show_frame(self):
        n = 384*216*3
        buf = self.frames[self.i*n:(self.i+1)*n]
        self.setPixmap(QPixmap.fromImage(QImage(buf, 384, 216, 384*3, QImage.Format_RGB888)))
        self.i = (self.i+1) % (len(self.frames)//n)


class Studio(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BinQuery  ·  镜头溯源")
        self.resize(960, 780)
        self.setStyleSheet("""
            QWidget {background:#191d25;color:#e2e9ef;font-size:14px}
            QPushButton {background:#303948;border:0;padding:10px;border-radius:6px}
            QPushButton:hover {background:#415067}
            QPushButton#drop {border:1px dashed #70839a;background:#222a36;padding:15px}
            QPushButton#primary {background:#79dec2;color:#10271f;font-weight:bold}
            QPushButton:disabled {color:#8792a2;background:#262c37}
            QTableWidget {background:#151920;border:0;selection-background-color:#274c52}
            QHeaderView::section {background:#303948;border:0;padding:7px}
        """)
        self.rows = []
        self.temp = None
        self.proc = QProcess(self)
        self.proc.finished.connect(self.done)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        def bar(*widgets):
            row = QHBoxLayout()
            for w in widgets:
                row.addStretch() if w is None else row.addWidget(w)
            layout.addLayout(row)

        self.status = QLabel("拖入或点击选择素材和样片")
        bar(QLabel("<b>BinQuery　 /　镜头溯源</b>"), None, self.status)
        self.src = Drop("01　源视频或文件夹", True)
        self.ref = Drop("02　选择一条样片", False)
        self.folder = QPushButton("选文件夹")
        self.folder.clicked.connect(self.pick_folder)
        self.go = QPushButton("开始检索")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.run)
        bar(self.src, self.folder, self.ref, self.go)
        self.left, self.right = Monitor(), Monitor()
        bar(None, self.left, None, self.right, None)
        self.caption = QLabel("左侧样片　 /　右侧源片　 ·　原速静音循环，时间单位为秒")
        self.only = QCheckBox("只看可复核")
        self.only.toggled.connect(self.filter_rows)
        bar(self.caption, None, self.only)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["保留", "样片区间", "状态", "源文件", "源片区间", "相似度"])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 55)
        for i in (1, 4):
            self.table.setColumnWidth(i, 144)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setShowGrid(False)
        self.table.currentCellChanged.connect(self.preview)
        self.table.itemChanged.connect(self.count)
        layout.addWidget(self.table)
        self.summary = QLabel()
        self.csv = QPushButton("导出完整 CSV")
        self.otio = QPushButton("导出已选 OTIO")
        self.csv.clicked.connect(lambda: self.save("csv"))
        self.otio.clicked.connect(lambda: self.save("otio"))
        bar(self.summary, None, self.csv, self.otio)
        for w in (self.src, self.ref):
            w.changed.connect(self.clear)
        self.clear()

    def pick_folder(self):
        path = QFileDialog.getExistingDirectory(self, "选择源素材目录")
        if path:
            self.src.assign([path])

    def clear(self):
        self.rows = []
        self.table.setRowCount(0)
        self.left.reset("样片")
        self.right.reset("源片")
        self.go.setEnabled(bool(self.src.paths and self.ref.paths))
        self.csv.setEnabled(False)
        self.count()
        self.status.setText("本机处理　·　素材不会上传")

    def run(self):
        if self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            return
        self.clear()
        self.temp = TemporaryDirectory()
        self.output = Path(self.temp.name)/"results.csv"
        for w in (self.src, self.ref, self.folder):
            w.setEnabled(False)
        self.go.setText("取消检索")
        self.status.setText("正在解码并比对画面…")
        prefix = [] if getattr(sys, "frozen", False) else ["-m", "binquery"]
        self.proc.start(sys.executable, [*prefix, "trace", "--source",
                        *map(str, self.src.paths), "--reference", str(self.ref.paths[0]),
                        "--out", str(self.output)])

    def done(self, code, state):
        for w in (self.src, self.ref, self.folder):
            w.setEnabled(True)
        self.go.setText("开始检索")
        err = bytes(self.proc.readAllStandardError()).decode(errors="replace")
        self.proc.readAllStandardOutput()
        if state == QProcess.CrashExit:
            self.status.setText("检索已停止")
            return
        if code:
            self.status.setText("检索失败")
            QMessageBox.warning(self, "检索失败", err[-1200:])
            return
        with self.output.open(encoding="utf-8-sig") as f:
            self.rows = list(csv.DictReader(f))
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            ok = r["status"] == "review"
            fields = ("", r["in_s"]+" – "+r["out_s"], LABELS[r["status"]],
                      Path(r["source"]).name, r["source_in_s"]+" – "+r["source_out_s"] if ok else "—",
                      r["similarity"])
            for j, text in enumerate(fields):
                item = QTableWidgetItem(text)
                if j == 0 and ok:
                    item.setCheckState(Qt.Unchecked)
                if j == 3:
                    item.setToolTip(r["source"])
                self.table.setItem(i, j, item)
        self.table.blockSignals(False)
        self.csv.setEnabled(True)
        self.filter_rows()
        self.count()
        self.status.setText("检索完成　·　逐条勾选要保留的片段")

    def filter_rows(self):
        first = None
        for i, r in enumerate(self.rows):
            ok = r["status"] == "review"
            self.table.setRowHidden(i, self.only.isChecked() and not ok)
            if first is None and ok:
                first = i
        if first is not None:
            self.table.setCurrentCell(first, 1)
        elif self.rows and not self.only.isChecked():
            self.table.setCurrentCell(0, 1)
        else:
            self.left.reset("没有候选")
            self.right.reset("没有候选")

    def preview(self, i, *_):
        if i < 0 or i >= len(self.rows):
            return
        r = self.rows[i]
        self.left.load(r["reference"], r["in_s"], r["out_s"])
        if r["source"]:
            self.right.load(r["source"], r["source_in_s"], r["source_out_s"])
        else:
            self.right.reset(LABELS[r["status"]])

    def selected(self):
        return [i for i, r in enumerate(self.rows) if r["status"] == "review"
                and self.table.item(i, 0).checkState() == CHECK]

    def count(self):
        n = len(self.selected())
        available = sum(r["status"] == "review" for r in self.rows)
        self.summary.setText(f"共 {len(self.rows)} 段　 ·　可复核 {available}　 ·　已选 {n}")
        self.otio.setEnabled(n > 0)

    def write(self, path, kind):
        selected = set(self.selected())
        if kind == "otio":
            data = export([(Path(r["source"]), Path(r["reference"]), float(r["in_s"]),
                            float(r["out_s"]), "review", float(r["source_in_s"]),
                            float(r["source_out_s"])) for i, r in enumerate(self.rows) if i in selected])
            with path.open("x", encoding="utf8") as f:
                f.write(data)
        else:
            with path.open("x", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, [*self.rows[0], "selected"])
                writer.writeheader()
                for i, r in enumerate(self.rows):
                    writer.writerow(dict(r, selected=int(i in selected)))

    def save(self, kind):
        name, _ = QFileDialog.getSaveFileName(self, "另存为新文件", "BinQuery."+kind, f"*.{kind}")
        if name:
            path = Path(name)
            if path.suffix.lower() != "."+kind:
                path = Path(name+"."+kind)
            try:
                self.write(path, kind)
                self.status.setText("已导出 "+path.name)
            except Exception as exc:
                QMessageBox.warning(self, "无法导出，请使用新文件名并检查原片", str(exc))

    def closeEvent(self, event):
        self.proc.kill()
        self.proc.waitForFinished(2000)
        self.left.reset("")
        self.right.reset("")
        if self.temp:
            self.temp.cleanup()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    if not all(map(shutil.which, ("ffmpeg", "ffprobe"))):
        QMessageBox.warning(None, "BinQuery", "请先安装 FFmpeg 和 ffprobe。")
        return 2
    studio = Studio()
    studio.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
