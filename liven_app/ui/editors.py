"""Редакторы: убрать фон, скрыть области, кадр 9:16 с поворотом; окно выбора сжатия."""
from pathlib import Path
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtGui import QPainterPath
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSlider, QVBoxLayout, QWidget)

from ..core import images, redact, removebg, video
from ..core.common import result_path
from ..core.tools import MODELS, model_ready
from . import theme


def to_qimage(arr: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(arr)
    h, w = arr.shape[:2]
    if arr.ndim == 2:
        return QImage(arr.data, w, h, w, QImage.Format_Grayscale8).copy()
    if arr.shape[2] == 4:
        return QImage(arr.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
    return QImage(arr.data, w, h, 3 * w, QImage.Format_RGB888).copy()


def preview_size(arr: np.ndarray, limit=1400) -> float:
    h, w = arr.shape[:2]
    return min(1.0, limit / max(h, w))


def shrink(arr: np.ndarray, s: float) -> np.ndarray:
    if s >= 1:
        return arr
    import cv2

    h, w = arr.shape[:2]
    return cv2.resize(arr, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)


class Canvas(QWidget):
    """Показывает картинку, вписанную в окно, и переводит координаты экран ↔ картинка."""

    def __init__(self):
        super().__init__()
        self.img: Optional[QImage] = None
        self.full_w = self.full_h = 1  # размеры оригинала, в чьих координатах всё считается
        self.checker = False
        self.message = ""
        self.setMinimumSize(640, 440)
        self.setMouseTracking(True)

    def set_image(self, img: QImage, full_w: int, full_h: int):
        self.img, self.full_w, self.full_h = img, full_w, full_h
        self.update()

    def view_rect(self) -> QRectF:
        W, H = self.width() - 40, self.height() - 40
        s = min(W / self.full_w, H / self.full_h)
        w, h = self.full_w * s, self.full_h * s
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def scale(self) -> float:
        return self.view_rect().width() / self.full_w

    def to_img(self, p: QPointF) -> QPointF:
        r = self.view_rect()
        s = self.scale()
        return QPointF(min(max((p.x() - r.x()) / s, 0), self.full_w), min(max((p.y() - r.y()) / s, 0), self.full_h))

    def to_view(self, r) -> QRectF:
        v = self.view_rect()
        s = self.scale()
        x, y, w, h = r
        return QRectF(v.x() + x * s, v.y() + y * s, w * s, h * s)

    def paint_extra(self, p: QPainter):
        pass

    def paintEvent(self, _):
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.window))
        bg = QPainterPath()
        bg.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        p.fillPath(bg, QColor(t.canvas))
        p.setClipPath(bg)
        if self.img is not None:
            r = self.view_rect()
            if self.checker:
                p.save()
                p.setClipRect(r)
                sz = 12
                for yy in range(int(r.top()), int(r.bottom()) + sz, sz):
                    for xx in range(int(r.left()), int(r.right()) + sz, sz):
                        dark = ((xx - int(r.left())) // sz + (yy - int(r.top())) // sz) % 2
                        p.fillRect(xx, yy, sz, sz, QColor(200, 200, 200) if dark else QColor(245, 245, 245))
                p.restore()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(r, self.img)
            self.paint_extra(p)
        if self.message:
            r = QRectF(0, 0, 300, 40)
            r.moveCenter(QRectF(self.rect()).center())
            pill = QPainterPath()
            pill.addRoundedRect(r, 20, 20)
            p.fillPath(pill, QColor(0, 0, 0, 150))
            p.setPen(QColor(255, 255, 255))
            p.drawText(r, Qt.AlignCenter, self.message)
        p.end()


class EditorWindow(QWidget):
    """Общее: Ctrl+Enter — сохранить, Esc — закрыть, сигнал closed."""

    closed = Signal()

    def __init__(self, title: str):
        super().__init__(None, Qt.Window)
        self.setObjectName("editor")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle(title)
        self.resize(1040, 760)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.save)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.save)
        QShortcut(QKeySequence("Esc"), self, activated=self.close)

    def save(self):
        pass

    def closeEvent(self, e):
        self.closed.emit()
        e.accept()

    @staticmethod
    def radio_row(options, on_change, default=0):
        """Сегментированный переключатель, как в macOS."""
        row = QHBoxLayout()
        row.setSpacing(10)
        box = QWidget()
        box.setObjectName("segbox")
        box.setAttribute(Qt.WA_StyledBackground)
        inner = QHBoxLayout(box)
        inner.setContentsMargins(2, 2, 2, 2)
        inner.setSpacing(2)
        group = QButtonGroup(box)
        group.setExclusive(True)
        for i, (key, text) in enumerate(options):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            group.addButton(b, i)
            inner.addWidget(b)
            if i == default:
                b.setChecked(True)
        group.idClicked.connect(lambda i: on_change(options[i][0]))
        row.addWidget(box)
        return row, group

    @staticmethod
    def toolbar(row) -> QFrame:
        bar = QFrame()
        bar.setObjectName("toolbar")
        row.setContentsMargins(12, 10, 12, 10)
        bar.setLayout(row)
        return bar

    @staticmethod
    def label(text, name="secondary") -> QLabel:
        lab = QLabel(text)
        lab.setObjectName(name)
        return lab

    @staticmethod
    def primary(text) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("primary")
        b.setCursor(Qt.PointingHandCursor)
        b.setDefault(True)
        return b

    def root_layout(self) -> QVBoxLayout:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 12)
        lay.setSpacing(10)
        return lay


# ---------------------------------------------------------------- Убрать фон
class RemoveBgEditor(EditorWindow):
    def __init__(self, path: Path, app):
        super().__init__(f"Убрать фон — {path.name}")
        self.path, self.app = path, app
        self.rgb = np.asarray(images.open_image(path).convert("RGB"))
        self.mask = None
        self.bg = "transparent"
        self.s = preview_size(self.rgb)
        self.small_rgb = shrink(self.rgb, self.s)

        self.canvas = Canvas()
        h, w = self.rgb.shape[:2]
        self.canvas.set_image(to_qimage(self.small_rgb), w, h)
        self.canvas.message = "Отделяю объект от фона…"

        row, _ = self.radio_row([("transparent", "Прозрачный"), ("white", "Белый"), ("black", "Чёрный"),
                                 ("blur", "Размытый")], self.set_bg)
        self.save_btn = self.primary("Сохранить")
        self.save_btn.setToolTip("Ctrl+Enter")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self.save)
        row.insertWidget(0, self.label("Фон", "secondary"))
        row.addStretch(1)
        row.addWidget(self.save_btn)
        lay = self.root_layout()
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.toolbar(row))

    def start(self) -> bool:
        if not model_ready("isnet"):
            ok = QMessageBox.question(
                None, "Нужна нейросеть",
                f"Для удаления фона один раз скачаю модель ({MODELS['isnet'][2]}). "
                "Потом всё работает без интернета. Скачать?")
            if ok != QMessageBox.Yes:
                return False
        self.show()
        rgb = self.rgb
        self.app.runner.run("Убираю фон", lambda job: removebg.mask(rgb, job), self.got_mask, show_after_ms=300)
        return True

    def got_mask(self, m):
        self.mask = m
        self.small_mask = shrink(m, self.s)
        self.canvas.message = ""
        self.save_btn.setEnabled(True)
        self.refresh()

    def set_bg(self, key):
        self.bg = key
        self.refresh()

    def refresh(self):
        if self.mask is None:
            return
        out = removebg.compose(self.small_rgb, self.small_mask, self.bg)
        self.canvas.checker = self.bg == "transparent"
        h, w = self.rgb.shape[:2]
        self.canvas.set_image(to_qimage(out), w, h)

    def save(self):
        if self.mask is None:
            return
        from PIL import Image

        out = removebg.compose(self.rgb, self.mask, self.bg)
        if self.bg == "transparent":
            dst = result_path(self.app.out_dir(), self.path, "без фона", "png")
            Image.fromarray(out, "RGBA").save(dst, "PNG")
        else:
            dst = result_path(self.app.out_dir(), self.path, "без фона", "jpg")
            Image.fromarray(out, "RGB").save(dst, "JPEG", quality=92)
        self.app.notify_done([dst])
        self.close()


# ---------------------------------------------------------------- Скрыть области
class RedactCanvas(Canvas):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.rects: List[tuple] = []
        self.drag_from: Optional[QPointF] = None
        self.drag_to: Optional[QPointF] = None
        self.setCursor(Qt.CrossCursor)

    def mousePressEvent(self, e):
        p = self.to_img(e.position())
        if e.button() == Qt.RightButton:
            for i in range(len(self.rects) - 1, -1, -1):
                x, y, w, h = self.rects[i]
                if x <= p.x() <= x + w and y <= p.y() <= y + h:
                    del self.rects[i]
                    self.changed.emit()
                    return
            return
        self.drag_from = self.drag_to = p

    def mouseMoveEvent(self, e):
        if self.drag_from is not None:
            self.drag_to = self.to_img(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if self.drag_from is None:
            return
        a, b = self.drag_from, self.to_img(e.position())
        self.drag_from = self.drag_to = None
        x, y = min(a.x(), b.x()), min(a.y(), b.y())
        w, h = abs(a.x() - b.x()), abs(a.y() - b.y())
        if w * self.scale() > 4 and h * self.scale() > 4:
            self.rects.append((x, y, w, h))
            self.changed.emit()
        self.update()

    def paint_extra(self, p: QPainter):
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 170), 1, Qt.DashLine))
        for r in self.rects:
            p.drawRect(self.to_view(r))
        if self.drag_from is not None and self.drag_to is not None:
            a, b = self.drag_from, self.drag_to
            p.setPen(QPen(QColor(93, 202, 165), 2))
            p.drawRect(self.to_view((min(a.x(), b.x()), min(a.y(), b.y()), abs(a.x() - b.x()), abs(a.y() - b.y()))))


class RedactEditor(EditorWindow):
    def __init__(self, path: Path, app):
        super().__init__(f"Скрыть области — {path.name}")
        self.path, self.app = path, app
        pil = images.open_image(path)
        self.has_alpha = pil.mode in ("RGBA", "LA", "P")
        self.arr = np.asarray(pil.convert("RGBA" if self.has_alpha else "RGB"))
        self.s = preview_size(self.arr)
        self.small = shrink(self.arr, self.s)
        self.mode, self.strength = "blur", 60

        self.canvas = RedactCanvas()
        self.canvas.changed.connect(self.refresh)
        h, w = self.arr.shape[:2]
        self.canvas.set_image(to_qimage(self.small), w, h)

        row, _ = self.radio_row([("blur", "Размыть"), ("pixel", "Пиксели"), ("black", "Закрасить")], self.set_mode)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(1, 100)
        self.slider.setValue(self.strength)
        self.slider.setFixedWidth(160)
        self.slider.valueChanged.connect(self.set_strength)
        faces = QPushButton("Найти лица")
        faces.clicked.connect(self.find_faces)
        undo = QPushButton("Отменить")
        undo.setToolTip("Ctrl+Z")
        undo.clicked.connect(self.undo)
        QShortcut(QKeySequence.Undo, self, activated=self.undo)
        save = self.primary("Сохранить")
        save.setToolTip("Ctrl+Enter")
        save.clicked.connect(self.save)
        row.addWidget(self.label("Сила"))
        row.addWidget(self.slider)
        row.addStretch(1)
        for b in (faces, undo, save):
            row.addWidget(b)
        lay = self.root_layout()
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.toolbar(row))
        lay.addWidget(self.label("Выдели мышью, что скрыть. Правый клик по области — убрать её."), 0, Qt.AlignHCenter)

    def start(self) -> bool:
        self.show()
        return True

    def set_mode(self, m):
        self.mode = m
        self.refresh()

    def set_strength(self, v):
        self.strength = v
        self.refresh()

    def undo(self):
        if self.canvas.rects:
            self.canvas.rects.pop()
            self.refresh()

    def refresh(self):
        s = self.s
        rects = [(x * s, y * s, w * s, h * s) for x, y, w, h in self.canvas.rects]
        out = redact.apply(self.small, rects, self.mode, self.strength)
        h, w = self.arr.shape[:2]
        self.canvas.set_image(to_qimage(out), w, h)

    def find_faces(self):
        arr = self.arr

        def got(rects):
            if not rects:
                QMessageBox.information(self, "Лица", "Лиц не нашлось. Выдели нужное вручную.")
                return
            self.canvas.rects.extend(rects)
            self.refresh()

        self.app.runner.run("Ищу лица", lambda job: redact.find_faces(arr[..., 2::-1], job), got)

    def save(self):
        from PIL import Image

        if not self.canvas.rects:
            QMessageBox.information(self, "Скрыть области", "Сначала выдели, что скрыть.")
            return
        out = redact.apply(self.arr, self.canvas.rects, self.mode, self.strength)
        ext = self.path.suffix.lower().lstrip(".")
        if ext not in ("png", "jpg", "jpeg", "webp"):
            ext = "png" if self.has_alpha else "jpg"
        dst = result_path(self.app.out_dir(), self.path, "скрыто", ext)
        images.save_as(Image.fromarray(out), dst, ext)  # метаданные (в т.ч. GPS) не переносятся
        self.app.notify_done([dst])
        self.close()


# ---------------------------------------------------------------- Кадр 9:16 и поворот
RATIOS = [("9:16", 9 / 16), ("4:5", 4 / 5), ("1:1", 1.0), ("16:9", 16 / 9), ("none", None)]


class CropCanvas(Canvas):
    def __init__(self):
        super().__init__()
        self.ratio: Optional[float] = 9 / 16
        self.zoom = 1.0
        self.cx = self.cy = 0.5  # центр рамки в долях кадра
        self.grab = None
        self.setCursor(Qt.OpenHandCursor)

    def crop(self):
        if self.ratio is None:
            return None
        W, H = self.full_w, self.full_h
        if W / H > self.ratio:
            h = H * self.zoom
            w = h * self.ratio
        else:
            w = W * self.zoom
            h = w / self.ratio
        x = min(max(self.cx * W - w / 2, 0), W - w)
        y = min(max(self.cy * H - h / 2, 0), H - h)
        return x, y, w, h

    def mousePressEvent(self, e):
        self.grab = self.to_img(e.position())
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self.grab is None:
            return
        p = self.to_img(e.position())
        self.cx += (p.x() - self.grab.x()) / self.full_w
        self.cy += (p.y() - self.grab.y()) / self.full_h
        self.cx, self.cy = min(max(self.cx, 0), 1), min(max(self.cy, 0), 1)
        self.grab = p
        self.update()

    def mouseReleaseEvent(self, e):
        self.grab = None
        self.setCursor(Qt.OpenHandCursor)

    def paint_extra(self, p: QPainter):
        c = self.crop()
        if not c:
            return
        v = self.view_rect()
        r = self.to_view(c)
        shade = QColor(0, 0, 0, 150)
        p.fillRect(QRectF(v.left(), v.top(), v.width(), r.top() - v.top()), shade)
        p.fillRect(QRectF(v.left(), r.bottom(), v.width(), v.bottom() - r.bottom()), shade)
        p.fillRect(QRectF(v.left(), r.top(), r.left() - v.left(), r.height()), shade)
        p.fillRect(QRectF(r.right(), r.top(), v.right() - r.right(), r.height()), shade)
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        for k in (1, 2):
            p.drawLine(QPointF(r.left() + r.width() * k / 3, r.top()), QPointF(r.left() + r.width() * k / 3, r.bottom()))
            p.drawLine(QPointF(r.left(), r.top() + r.height() * k / 3), QPointF(r.right(), r.top() + r.height() * k / 3))


class CropEditor(EditorWindow):
    def __init__(self, path: Path, app):
        super().__init__(f"Кадр и поворот — {path.name}")
        self.path, self.app = path, app
        self.rotation = 0
        self.ratio_key = "9:16"
        frame_png = video.frame(path)
        self.base = QImage(str(frame_png))

        self.canvas = CropCanvas()
        self.apply_rotation()

        row, _ = self.radio_row([(k, "Без обрезки" if k == "none" else k) for k, _ in RATIOS], self.set_ratio)
        left = QPushButton("↺")
        right = QPushButton("↻")
        left.setObjectName("icon")
        right.setObjectName("icon")
        left.setToolTip("Повернуть против часовой")
        right.setToolTip("Повернуть по часовой")
        left.clicked.connect(lambda: self.rotate(-90))
        right.clicked.connect(lambda: self.rotate(90))
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(30, 100)
        self.zoom.setValue(100)
        self.zoom.setFixedWidth(130)
        self.zoom.valueChanged.connect(self.set_zoom)
        save = self.primary("Сохранить")
        save.setToolTip("Ctrl+Enter")
        save.clicked.connect(self.save)
        row.addWidget(self.label("Рамка"))
        row.addWidget(self.zoom)
        row.addStretch(1)
        row.addWidget(left)
        row.addWidget(right)
        row.addWidget(save)
        lay = self.root_layout()
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.toolbar(row))
        lay.addWidget(self.label("Перетащи рамку мышью, чтобы выбрать, какая часть кадра останется."), 0, Qt.AlignHCenter)

    def start(self) -> bool:
        self.show()
        return True

    def apply_rotation(self):
        from PySide6.QtGui import QTransform

        img = self.base.transformed(QTransform().rotate(self.rotation)) if self.rotation else self.base
        self.canvas.set_image(img, img.width(), img.height())

    def rotate(self, deg):
        self.rotation = (self.rotation + deg) % 360
        self.canvas.cx = self.canvas.cy = 0.5
        self.apply_rotation()

    def set_ratio(self, key):
        self.ratio_key = key
        self.canvas.ratio = dict(RATIOS)[key]
        self.canvas.update()

    def set_zoom(self, v):
        self.canvas.zoom = v / 100
        self.canvas.update()

    def save(self):
        crop = self.canvas.crop()
        if crop is None and self.rotation == 0:
            QMessageBox.information(self, "Кадр", "Выбери пропорцию или поверни видео.")
            return
        label = self.ratio_key.replace(":", "x") if crop else "повёрнуто"
        path, rot, out = self.path, self.rotation, self.app.out_dir()
        self.app.runner.run("Кадрирую видео", lambda job: video.crop_rotate(path, rot, crop, label, out, job),
                            lambda dst: self.app.notify_done([dst]), show_after_ms=0)
        self.close()


# ---------------------------------------------------------------- Сжать видео
class CompressDialog(QDialog):
    CHOICES = [("size:10", "До 10 МБ", "мессенджеры"), ("size:25", "До 25 МБ", "почта"),
               ("size:50", "До 50 МБ", "соцсети"), ("q:720", "720p", "лёгкое"), ("q:1080", "1080p", "качество")]

    def __init__(self, paths: List[Path]):
        super().__init__(None, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Сжать видео")
        self.choice = None
        total = sum(p.stat().st_size for p in paths) / 1048576
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 20)
        lay.setSpacing(6)
        names = paths[0].name if len(paths) == 1 else f"{len(paths)} видео"
        title = QLabel("Как сжать видео?")
        title.setObjectName("title")
        sub = QLabel(f"{names} · сейчас {total:.1f} МБ")
        sub.setObjectName("secondary")
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(10)
        for key, name, hint in self.CHOICES:
            b = QPushButton(f"{name}\n{hint}")
            b.setObjectName("card")
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumSize(128, 64)
            b.clicked.connect(lambda _=False, k=key: self.pick(k))
            row.addWidget(b)
        lay.addLayout(row)

    def pick(self, key):
        self.choice = key
        self.accept()
