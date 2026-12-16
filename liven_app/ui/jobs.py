"""Фоновые задачи с окном прогресса и кнопкой «Отмена»."""
import threading
import traceback
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QLabel, QProgressBar, QPushButton, QVBoxLayout

from ..core.common import Cancelled, Job, UserError, log


class _Bridge(QObject):
    progress = Signal(float, str)
    finished = Signal(object)
    failed = Signal(object)


class ProgressWindow(QDialog):
    def __init__(self, title: str, on_cancel):
        super().__init__(None, Qt.WindowStaysOnTopHint)
        self.setWindowTitle(title)
        self.setFixedWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("title")
        self.label = QLabel("Начинаю…")
        self.label.setObjectName("secondary")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        btn = QPushButton("Отмена")
        btn.clicked.connect(on_cancel)
        lay.addWidget(head)
        lay.addWidget(self.bar)
        lay.addWidget(self.label)
        lay.addWidget(btn, alignment=Qt.AlignRight)
        self._on_cancel = on_cancel

    def set(self, v: float, text: str):
        self.bar.setValue(int(v * 1000))
        if text:
            self.label.setText(text)

    def closeEvent(self, e):
        self._on_cancel()
        e.accept()


class Runner:
    def __init__(self, on_error: Callable[[Exception], None]):
        self.on_error = on_error
        self.active = set()

    def run(self, title: str, fn: Callable[[Job], object], on_done: Optional[Callable[[object], None]] = None,
            show_after_ms: int = 600) -> Job:
        bridge = _Bridge()
        job = Job(lambda v, t: bridge.progress.emit(v, t))
        win = ProgressWindow(title, lambda: job.cancel_event.set())
        shower = QTimer(singleShot=True, interval=show_after_ms)
        shower.timeout.connect(win.show)
        bridge.progress.connect(win.set)
        entry = (bridge, win, shower)
        self.active.add(entry)

        def cleanup():
            shower.stop()
            win.hide()
            win.deleteLater()
            self.active.discard(entry)

        def ok(res):
            cleanup()
            if on_done:
                on_done(res)

        def bad(err):
            cleanup()
            if not isinstance(err, Cancelled):
                self.on_error(err)

        bridge.finished.connect(ok)
        bridge.failed.connect(bad)

        def work():
            try:
                res = fn(job)
                bridge.finished.emit(res)
            except Exception as e:
                if not isinstance(e, (UserError, Cancelled)):
                    log(traceback.format_exc())
                bridge.failed.emit(e)

        shower.start()
        threading.Thread(target=work, daemon=True).start()
        return job
