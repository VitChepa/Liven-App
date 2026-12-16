"""Колесо: окно-приёмник перетаскивания. Сектор, над которым отпустили файл, и есть выбранное действие."""
import math
from pathlib import Path
from typing import List

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

from ..core import registry
from . import glass, theme

SIZE = 420          # окно чуть больше круга — место под мягкую тень
R_DISC = 192        # стеклянный круг
R_OUT = 184         # внешний край секторов
R_IN = 66           # центр — «отмена»

TITLES = {registry.FORMATS: ("Форматы", theme.ACCENT), registry.TOOLS: ("Инструменты", theme.ACCENT_TOOLS)}


def _sector_path(c: QPointF, r_in: float, r_out: float, start: float, sweep: float) -> QPainterPath:
    outer = QRectF(c.x() - r_out, c.y() - r_out, 2 * r_out, 2 * r_out)
    inner = QRectF(c.x() - r_in, c.y() - r_in, 2 * r_in, 2 * r_in)
    path = QPainterPath()
    path.arcMoveTo(outer, start)
    path.arcTo(outer, start, sweep)
    path.arcTo(inner, start + sweep, -sweep)
    path.closeSubpath()
    return path


class Wheel(QWidget):
    picked = Signal(list, str)  # пути, id действия

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setAcceptDrops(True)
        self.setFixedSize(SIZE, SIZE)
        self.mode = registry.FORMATS
        self.paths: List[Path] = []
        self.items: List[registry.Item] = []
        self.hover = -1
        self.got_drag = False
        self.backdrop = QPixmap()
        self.native_glass = False
        self._close_timer = QTimer(self, singleShot=True, interval=400)
        self._close_timer.timeout.connect(self.hide)

    # ---------- открытие и режимы ----------
    def open_at(self, pos: QPoint, mode: str) -> None:
        self._close_timer.stop()
        self.mode = mode
        self.paths, self.items, self.hover, self.got_drag = [], [], -1, False
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        x = min(max(pos.x() - SIZE // 2, g.left()), g.right() - SIZE)
        y = min(max(pos.y() - SIZE // 2, g.top()), g.bottom() - SIZE)
        self.move(x, y)
        self.dark = theme.is_dark()
        disc = QRect(SIZE // 2 - R_DISC, SIZE // 2 - R_DISC, 2 * R_DISC, 2 * R_DISC)
        self.native_glass = glass.mac_vibrancy(self, disc, R_DISC)
        # Снимок того, что под колесом, — до показа окна, иначе снимем само колесо.
        self.backdrop = QPixmap() if self.native_glass else glass.frosted_snapshot(QRect(x, y, SIZE, SIZE), self.dark)
        self.show()
        self.raise_()
        self.update()

    def switch_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        self.mode = mode
        self.items = registry.items_for(self.paths, mode)
        self.hover = -1
        self.update()

    def close_later(self) -> None:
        if self.isVisible():
            self._close_timer.start()

    # ---------- геометрия ----------
    def _center(self) -> QPointF:
        return QPointF(SIZE / 2, SIZE / 2)

    def sector_at(self, p: QPointF) -> int:
        n = len(self.items)
        if not n:
            return -1
        c = self._center()
        dx, dy = p.x() - c.x(), p.y() - c.y()
        r = math.hypot(dx, dy)
        if r < R_IN or r > R_DISC + 14:
            return -1
        step = 360 / n
        a = (math.degrees(math.atan2(dx, -dy)) + 360 + step / 2) % 360
        return int(a // step) % n

    # ---------- перетаскивание ----------
    @staticmethod
    def _files(e) -> List[Path]:
        md = e.mimeData()
        if not md.hasUrls():
            return []
        out = []
        for u in md.urls():
            if u.isLocalFile():
                p = Path(u.toLocalFile())
                if p.is_file():
                    out.append(p)
        return out

    def dragEnterEvent(self, e):
        files = self._files(e)
        if not files:
            e.ignore()
            return
        self._close_timer.stop()
        self.paths = files
        self.items = registry.items_for(files, self.mode)
        self.got_drag = True
        e.setDropAction(Qt.CopyAction)  # важно: копия, чтобы Проводник/Finder не переместил файл
        e.accept()
        self.update()

    def dragMoveEvent(self, e):
        h = self.sector_at(e.position())
        if h != self.hover:
            self.hover = h
            self.update()
        e.setDropAction(Qt.CopyAction)
        e.accept()

    def dragLeaveEvent(self, e):
        self.hover = -1
        self.update()

    def dropEvent(self, e):
        idx = self.sector_at(e.position())
        e.setDropAction(Qt.CopyAction)
        e.accept()
        paths, items = list(self.paths), list(self.items)
        self.hide()
        if 0 <= idx < len(items):
            item_id = items[idx].id
            QTimer.singleShot(0, lambda: self.picked.emit(paths, item_id))

    # ---------- рисование ----------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        c = self._center()
        dark = getattr(self, "dark", False)
        title, accent_hex = TITLES[self.mode]
        accent = QColor(accent_hex)
        text = QColor(245, 245, 247) if dark else QColor(29, 29, 31)
        secondary = QColor(160, 160, 166) if dark else QColor(110, 110, 115)

        # Мягкая тень вокруг круга.
        grad = QRadialGradient(c, R_DISC + 16)
        edge = R_DISC / (R_DISC + 16)
        grad.setColorAt(edge - 0.03, QColor(0, 0, 0, 60 if dark else 38))
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(grad)
        p.drawEllipse(c, R_DISC + 16, R_DISC + 16)

        # Стекло: системное размытие (Mac), размытый снимок (Windows) или просто матовый круг.
        disc = QPainterPath()
        disc.addEllipse(c, R_DISC, R_DISC)
        if self.native_glass:
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillPath(disc, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            tint = QColor(30, 30, 32, 70) if dark else QColor(255, 255, 255, 80)
        elif not self.backdrop.isNull():
            p.save()
            p.setClipPath(disc)
            p.drawPixmap(QRectF(0, 0, SIZE, SIZE), self.backdrop, QRectF(self.backdrop.rect()))
            p.restore()
            tint = QColor(32, 32, 34, 165) if dark else QColor(250, 250, 252, 165)
        else:
            tint = QColor(36, 36, 38, 238) if dark else QColor(246, 246, 248, 238)
        p.fillPath(disc, tint)

        # Тонкая кромка стекла: светлый блик внутри и тёмная линия снаружи.
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 50 if dark else 190), 1.2))
        p.drawEllipse(c, R_DISC - 1.2, R_DISC - 1.2)
        p.setPen(QPen(QColor(0, 0, 0, 90 if dark else 35), 0.8))
        p.drawEllipse(c, R_DISC, R_DISC)

        n = len(self.items)
        step = 360 / n if n else 0
        # Разделители секторов — волосяные линии.
        if n > 1:
            p.setPen(QPen(QColor(255, 255, 255, 28) if dark else QColor(0, 0, 0, 22), 1))
            for i in range(n):
                a = math.radians(i * step - step / 2)
                p.drawLine(QPointF(c.x() + (R_IN + 4) * math.sin(a), c.y() - (R_IN + 4) * math.cos(a)),
                           QPointF(c.x() + (R_OUT - 4) * math.sin(a), c.y() - (R_OUT - 4) * math.cos(a)))

        # Подсветка сектора под курсором: залитая «таблетка» со скруглёнными углами.
        if 0 <= self.hover < n:
            gap = 3.5 if n > 1 else 0
            start = 90 - (self.hover * step - step / 2) - gap
            sweep = -(step - 2 * gap)
            path = _sector_path(c, R_IN + 9, R_OUT - 9, start, sweep) if n > 1 else None
            fill = QColor(accent)
            if path is None:
                path = QPainterPath()
                path.addEllipse(c, R_OUT - 9, R_OUT - 9)
                inner = QPainterPath()
                inner.addEllipse(c, R_IN + 9, R_IN + 9)
                path = path.subtracted(inner)
            p.setPen(QPen(fill, 12, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(fill)
            p.drawPath(path)

        # Подписи.
        for i, it in enumerate(self.items):
            ang = math.radians(i * step)
            rm = (R_IN + R_OUT) / 2 + 6
            tx, ty = c.x() + rm * math.sin(ang), c.y() - rm * math.cos(ang)
            on = i == self.hover
            f = QFont()
            f.setPixelSize(16 if len(it.label) < 10 else 14)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255) if on else text)
            dy = -9 if it.hint else 0
            p.drawText(QRectF(tx - 75, ty - 11 + dy, 150, 22), Qt.AlignCenter, it.label)
            if it.hint:
                f.setWeight(QFont.Normal)
                f.setPixelSize(11)
                p.setFont(f)
                p.setPen(QColor(255, 255, 255, 215) if on else secondary)
                p.drawText(QRectF(tx - 75, ty + 3, 150, 16), Qt.AlignCenter, it.hint)

        # Центр — кнопка отмены.
        p.setPen(QPen(QColor(255, 255, 255, 40) if dark else QColor(0, 0, 0, 20), 1))
        p.setBrush(QColor(58, 58, 62, 190) if dark else QColor(255, 255, 255, 200))
        p.drawEllipse(c, R_IN - 8, R_IN - 8)
        f = QFont()
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(accent)
        p.drawText(QRectF(c.x() - 55, c.y() - 30, 110, 16), Qt.AlignCenter, title)
        p.setPen(secondary)
        f = QFont()
        if self.got_drag and n:
            f.setPixelSize(22)
            p.setFont(f)
            p.drawText(QRectF(c.x() - 20, c.y() - 15, 40, 26), Qt.AlignCenter, "×")
        else:
            f.setPixelSize(11)
            p.setFont(f)
            msg = "наведи файл" if not self.got_drag else "нет действий"
            p.drawText(QRectF(c.x() - 52, c.y() - 10, 104, 16), Qt.AlignCenter, msg)
        f3 = QFont()
        f3.setPixelSize(10)
        p.setFont(f3)
        other = "Ctrl — инструменты" if self.mode == registry.FORMATS else "Shift — форматы"
        p.drawText(QRectF(c.x() - 55, c.y() + 13, 110, 14), Qt.AlignCenter, other)
        p.end()


class DragWatcher:
    """Каждые 16 мс смотрит: тащит ли человек что-то и не нажал ли Shift/Ctrl."""

    KEYS = {"shift": registry.FORMATS, "ctrl": registry.TOOLS}

    def __init__(self, wheel: Wheel, state, is_enabled):
        self.wheel, self.state, self.is_enabled = wheel, state, is_enabled
        self.down = False
        self.dragging = False
        self.own = False
        self.start = QPoint()
        self.prev_mods = set()
        self.timer = QTimer(interval=16)
        self.timer.timeout.connect(self.tick)

    def start_watching(self):
        if self.state.supported:
            self.timer.start()

    def tick(self):
        from PySide6.QtGui import QCursor

        st = self.state
        ld = st.left_down()
        pos = QCursor.pos()
        if ld and not self.down:
            self.down, self.dragging, self.start = True, False, pos
            top = QApplication.topLevelAt(pos)
            # Рисование в наших редакторах — тоже перетаскивание мышью, колесо там не нужно.
            self.own = top is not None and top is not self.wheel
        elif ld and self.down and not self.dragging:
            if (pos - self.start).manhattanLength() > 8:
                self.dragging = True
        elif not ld and self.down:
            self.down = self.dragging = False
            self.wheel.close_later()

        mods = st.modifiers()
        pressed = mods - self.prev_mods
        self.prev_mods = mods

        if self.wheel.isVisible() and st.esc():
            self.wheel.hide()
            return
        if not pressed or not self.dragging or not ld or self.own or not self.is_enabled():
            return
        key = "shift" if "shift" in pressed else "ctrl" if "ctrl" in pressed else None
        if not key:
            return
        mode = self.KEYS[key]
        if self.wheel.isVisible():
            self.wheel.switch_mode(mode)
        else:
            self.wheel.open_at(pos, mode)
