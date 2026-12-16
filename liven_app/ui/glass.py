"""Размытое стекло под колесом.

macOS: системный NSVisualEffectView (как у меню и Пункта управления) — размытие живое.
Windows: снимок экрана под колесом в момент открытия, размытый, — колесо стоит на месте,
так что выглядит так же, а работает на любой Windows 10/11.
"""
import sys

from PySide6.QtCore import QRect
from PySide6.QtGui import QGuiApplication, QImage, QPixmap

_mac_views = {}


def mac_vibrancy(widget, rect: QRect, radius: float) -> bool:
    """Подкладывает системное размытие под окно. True, если получилось."""
    if sys.platform != "darwin":
        return False
    try:
        import objc
        from AppKit import NSVisualEffectView, NSWindowBelow
        from Foundation import NSMakeRect

        nsview = objc.objc_object(c_void_p=int(widget.winId()))
        content = nsview.window().contentView()
        h = content.bounds().size.height
        # В Cocoa ось Y идёт снизу вверх.
        frame = NSMakeRect(rect.x(), h - rect.y() - rect.height(), rect.width(), rect.height())
        ev = _mac_views.get(id(widget))
        if ev is None:
            ev = NSVisualEffectView.alloc().initWithFrame_(frame)
            ev.setBlendingMode_(0)  # behindWindow
            ev.setState_(1)         # всегда активно
            ev.setMaterial_(13)     # hudWindow — светлое/тёмное стекло по теме системы
            ev.setWantsLayer_(True)
            ev.layer().setCornerRadius_(radius)
            ev.layer().setMasksToBounds_(True)
            content.superview().addSubview_positioned_relativeTo_(ev, NSWindowBelow, content)
            _mac_views[id(widget)] = ev
        else:
            ev.setFrame_(frame)
            ev.layer().setCornerRadius_(radius)
        return True
    except Exception:
        return False


def frosted_snapshot(global_rect: QRect, dark: bool) -> QPixmap:
    """Снимок экрана под прямоугольником, сильно размытый и чуть насыщенный. Пустой — если нельзя."""
    if sys.platform == "darwin":
        return QPixmap()  # на Mac снимок экрана требует отдельного разрешения — не просим
    try:
        screen = QGuiApplication.screenAt(global_rect.center()) or QGuiApplication.primaryScreen()
        g = screen.geometry()
        pm = screen.grabWindow(0, global_rect.x() - g.x(), global_rect.y() - g.y(),
                               global_rect.width(), global_rect.height())
        if pm.isNull():
            return QPixmap()
        return frost(pm)
    except Exception:
        return QPixmap()


def frost(pm: QPixmap) -> QPixmap:
    try:
        import cv2
        import numpy as np

        img = pm.toImage().convertToFormat(QImage.Format_RGB888)
        w, h = img.width(), img.height()
        arr = np.frombuffer(img.constBits(), np.uint8, img.bytesPerLine() * h).reshape(h, img.bytesPerLine())
        arr = arr[:, : w * 3].reshape(h, w, 3).copy()
        small = cv2.resize(arr, (max(1, w // 6), max(1, h // 6)), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), 6)
        hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
        hsv[..., 1] = cv2.multiply(hsv[..., 1], 1.4)
        small = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
        big = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
        big = np.ascontiguousarray(big)
        out = QImage(big.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        out.setDevicePixelRatio(pm.devicePixelRatio())
        return QPixmap.fromImage(out)
    except Exception:
        return QPixmap()
