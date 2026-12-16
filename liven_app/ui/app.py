"""Сама программа: значок в трее, колесо, запуск действий и уведомления."""
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Callable, List

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon

from ..core import autostart, docs, images, registry, video
from ..core.common import Job, UserError
from ..core.paths import APP_TITLE, IS_MAC, IS_WIN, data_dir, log_file
from ..core.settings import Settings
from ..core.tools import LIBREOFFICE_PAGE
from . import input_state, theme
from .editors import CompressDialog, CropEditor, RedactEditor, RemoveBgEditor
from .jobs import Runner
from .wheel import DragWatcher, Wheel

HELP = (
    "Как пользоваться:\n\n"
    "1. Начни тащить файл (или несколько) мышью — из папки, с рабочего стола, из браузера загрузок.\n"
    "2. Не отпуская кнопку, нажми Shift — появится колесо форматов.\n"
    "   Ctrl — колесо инструментов (убрать фон, скрыть области, сжать видео, кадр 9:16).\n"
    "3. Отпусти файл на нужном секторе. Отпустить в центре — отмена.\n\n"
    "Результаты складываются в одну папку — её можно открыть и сменить в меню значка.\n"
    "Без перетаскивания: меню значка → «Открыть файл…»."
)


def reveal(path: Path) -> None:
    path = Path(path)
    try:
        if IS_WIN:
            if path.is_file():
                subprocess.Popen(["explorer", "/select,", str(path)])
            else:
                os.startfile(str(path))
        elif IS_MAC:
            subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])
    except Exception:
        pass


class LivenApp:
    def __init__(self, qapp: QApplication):
        self.qapp = qapp
        self.settings = Settings.load()
        self.runner = Runner(self.show_error)
        self.editors = []
        self.editor_queue: List[Callable] = []
        self.last_result = None

        self.tray = QSystemTrayIcon(theme.tray_icon())
        self.tray.setToolTip(f"{APP_TITLE}: тащи файл и жми Shift или Ctrl")
        self.tray.messageClicked.connect(lambda: self.last_result and reveal(self.last_result))
        self.tray.activated.connect(self._tray_activated)
        first_run = not (data_dir() / ".welcomed").exists()
        if first_run and getattr(sys, "frozen", False) and autostart.supported():
            try:
                autostart.set_enabled(True)
            except Exception:
                pass
        self._build_menu()
        self.tray.show()

        self.wheel = Wheel()
        self.wheel.picked.connect(self.handle)
        self.state = input_state.create()
        self.watcher = DragWatcher(self.wheel, self.state, lambda: self.settings.enabled)
        self.watcher.start_watching()

        if not (data_dir() / ".welcomed").exists():
            (data_dir() / ".welcomed").write_text("1")
            self.tray.showMessage(APP_TITLE, "Я в трее. Начни тащить файл и нажми Shift или Ctrl.",
                                  QSystemTrayIcon.Information, 6000)

    # ---------------------------------------------------------------- меню
    def _build_menu(self):
        m = QMenu()
        m.addAction("Открыть файл…", self.open_files)
        m.addSeparator()
        self.act_enabled = QAction("Включено", m, checkable=True, checked=self.settings.enabled)
        self.act_enabled.toggled.connect(self._toggle_enabled)
        m.addAction(self.act_enabled)
        m.addAction("Папка результатов", lambda: reveal(self.out_dir()))
        m.addAction("Сменить папку результатов…", self.choose_out_dir)
        self.act_open_after = QAction("Открывать папку после готовности", m, checkable=True,
                                      checked=self.settings.open_folder_after)
        self.act_open_after.toggled.connect(self._toggle_open_after)
        m.addAction(self.act_open_after)
        if autostart.supported():
            act_auto = QAction("Запускать вместе с системой", m, checkable=True, checked=autostart.is_enabled())
            act_auto.toggled.connect(autostart.set_enabled)
            m.addAction(act_auto)
        m.addSeparator()
        m.addAction("Как пользоваться", lambda: QMessageBox.information(None, APP_TITLE, HELP))
        m.addAction("Журнал ошибок", lambda: reveal(log_file()) if log_file().exists() else None)
        m.addAction("Выход", self.qapp.quit)
        self.menu = m
        self.tray.setContextMenu(m)

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.open_files()

    def _toggle_enabled(self, v):
        self.settings.enabled = v
        self.settings.save()

    def _toggle_open_after(self, v):
        self.settings.open_folder_after = v
        self.settings.save()

    def choose_out_dir(self):
        d = QFileDialog.getExistingDirectory(None, "Куда складывать результаты", str(self.out_dir()))
        if d:
            self.settings.output_dir = d
            self.settings.save()

    def out_dir(self) -> Path:
        return self.settings.out

    def open_files(self):
        files, _ = QFileDialog.getOpenFileNames(None, "Выбери файлы")
        paths = [Path(f) for f in files]
        if not paths:
            return
        menu = QMenu()
        for wheel, title in ((registry.FORMATS, "Форматы"), (registry.TOOLS, "Инструменты")):
            items = registry.items_for(paths, wheel)
            if not items:
                continue
            menu.addSection(title)
            for it in items:
                label = f"{it.label} — {it.hint}" if it.hint else it.label
                menu.addAction(label, lambda i=it.id: self.handle(paths, i))
        if menu.isEmpty():
            QMessageBox.information(None, APP_TITLE, "Для этих файлов действий нет.")
            return
        menu.exec(QCursor.pos())

    # ---------------------------------------------------------------- результат и ошибки
    def notify_done(self, results: list):
        results = [Path(r) for r in results if r]
        if not results:
            return
        self.last_result = results[0] if len(results) == 1 else results[0].parent
        text = results[0].name if len(results) == 1 else f"Файлов: {len(results)}"
        self.tray.showMessage("Готово", f"{text}\nНажми, чтобы открыть папку", QSystemTrayIcon.Information, 5000)
        if self.settings.open_folder_after:
            reveal(self.last_result)

    def show_error(self, err: Exception):
        if isinstance(err, docs.NeedLibreOffice):
            b = QMessageBox.question(None, "Нужен LibreOffice",
                                     f"{err}\n\nОткрыть страницу загрузки? После установки просто повтори действие.")
            if b == QMessageBox.Yes:
                webbrowser.open(LIBREOFFICE_PAGE)
            return
        text = str(err) if isinstance(err, UserError) else f"Что-то пошло не так: {err}\nПодробности в журнале."
        QMessageBox.warning(None, APP_TITLE, text)

    # ---------------------------------------------------------------- действия
    def batch(self, title: str, paths: List[Path], fn: Callable[[Path, Job], Path]):
        """Обработать файлы по одному в фоне; ошибки отдельных файлов не останавливают остальные."""
        def work(job: Job):
            results, errors = [], []
            n = len(paths)
            for i, p in enumerate(paths):
                job.check()
                sub = Job(lambda v, t, i=i, name=p.name: job.progress((i + v) / n, f"{name}: {t}" if n > 1 else t))
                sub.cancel_event = job.cancel_event
                try:
                    results.append(fn(p, sub))
                except UserError as e:
                    if n == 1:
                        raise
                    errors.append(f"{p.name}: {e}")
            if errors and not results:
                raise UserError("\n".join(errors))
            return results, errors

        def done(res):
            results, errors = res
            if errors:
                QMessageBox.warning(None, APP_TITLE, "Не все файлы получились:\n" + "\n".join(errors))
            self.notify_done(results)

        self.runner.run(title, work, done)

    def handle(self, paths: List[Path], item_id: str):
        out = self.out_dir()
        kind, _, arg = item_id.partition(":")
        if item_id == "onepdf":
            self.runner.run("Собираю PDF", lambda job: [docs.one_pdf(paths, out, job)], self.notify_done)
        elif kind == "img":
            self.batch(f"Перевожу в {arg.upper()}", paths, lambda p, j: images.convert(p, arg, out, j))
        elif kind == "vid" and arg == "mp3":
            self.batch("Вытаскиваю звук", paths, lambda p, j: video.extract_mp3(p, out, j))
        elif kind == "vid" and arg == "mute":
            self.batch("Убираю звук", paths, lambda p, j: video.mute(p, out, j))
        elif kind == "vid":
            self.batch(f"Перевожу в {arg.upper()}", paths, lambda p, j: video.convert(p, arg, out, j))
        elif kind == "doc":
            self.batch("Перевожу в PDF", paths, lambda p, j: docs.office_to_pdf(p, out, j))
        elif kind == "pages":
            self.batch("Раскладываю по страницам", paths, lambda p, j: docs.to_page_images(p, arg, out, j))
        elif kind == "pdf" and arg == "docx":
            self.batch("Перевожу PDF в Word", paths, lambda p, j: docs.pdf_to_docx(p, out, j))
        elif item_id == "dlg:compress":
            self.compress(paths)
        elif kind == "ed":
            cls = {"removebg": RemoveBgEditor, "redact": RedactEditor, "crop": CropEditor}[arg]
            for p in images.sort_files(paths):
                self.editor_queue.append(lambda p=p: cls(p, self))
            if not self.editors:
                self.next_editor()

    def compress(self, paths: List[Path]):
        d = CompressDialog(paths)
        d.raise_()
        d.activateWindow()
        if not d.exec() or not d.choice:
            return
        how, _, val = d.choice.partition(":")
        out = self.out_dir()
        if how == "size":
            self.batch("Сжимаю видео", paths, lambda p, j: video.compress_to_size(p, float(val), out, j))
        else:
            self.batch("Сжимаю видео", paths, lambda p, j: video.compress_quality(p, int(val), out, j))

    def next_editor(self):
        """Несколько файлов открываются в редакторе по очереди."""
        while self.editor_queue:
            make = self.editor_queue.pop(0)
            try:
                ed = make()
            except UserError as e:
                self.show_error(e)
                continue
            except Exception as e:
                self.show_error(e)
                continue
            self.editors.append(ed)
            ed.closed.connect(lambda ed=ed: self._editor_closed(ed))
            if ed.start():
                ed.raise_()
                ed.activateWindow()
                return
            self.editors.remove(ed)
            ed.deleteLater()

    def _editor_closed(self, ed):
        if ed in self.editors:
            self.editors.remove(ed)
        ed.deleteLater()
        self.next_editor()


def main():
    if IS_WIN:
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LivenApp")
        except Exception:
            pass
    qapp = QApplication(sys.argv)
    qapp.setApplicationName(APP_TITLE)
    qapp.setQuitOnLastWindowClosed(False)
    theme.apply(qapp)
    qapp.setWindowIcon(theme.app_icon())

    lock = QLockFile(str(data_dir() / "livenapp.lock"))
    if not lock.tryLock(100):
        QMessageBox.information(None, APP_TITLE, "Liven App уже запущена — значок в трее.")
        return 0
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, APP_TITLE, "Не нашёл системный трей.")
    qapp._liven = LivenApp(qapp)

    def follow_theme(*_):
        """Система переключила светлую/тёмную тему — перекрашиваем окна и значки."""
        theme.apply(qapp)
        qapp.setWindowIcon(theme.app_icon())
        qapp._liven.tray.setIcon(theme.tray_icon())

    try:
        qapp.styleHints().colorSchemeChanged.connect(follow_theme)
    except Exception:
        pass  # держим ссылку, пока программа работает
    return qapp.exec()
