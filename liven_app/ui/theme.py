"""Оформление в духе macOS: светлая и тёмная тема, фирменный голубой «Ливня»."""
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#00A1FF"
ACCENT_HOVER = "#31B3FF"
ACCENT_TOOLS = "#8E6CF5"  # колесо инструментов, чтобы отличалось от форматов


@dataclass
class Theme:
    dark: bool
    window: str
    panel: str
    canvas: str
    text: str
    secondary: str
    border: str
    control: str
    control_checked: str


LIGHT = Theme(False, "#F5F5F7", "#FFFFFF", "#E8E8ED", "#1D1D1F", "#6E6E73", "rgba(0,0,0,0.10)",
              "rgba(0,0,0,0.06)", "#FFFFFF")
DARK = Theme(True, "#1E1E20", "#2A2A2D", "#141416", "#F5F5F7", "#98989D", "rgba(255,255,255,0.12)",
             "rgba(255,255,255,0.08)", "#5A5A5F")


def is_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return QApplication.palette().window().color().lightness() < 110


def current() -> Theme:
    return DARK if is_dark() else LIGHT


def qss(t: Theme) -> str:
    return f"""
    QWidget#editor, QDialog {{ background: {t.window}; color: {t.text}; }}
    QLabel {{ color: {t.text}; background: transparent; }}
    QLabel#secondary {{ color: {t.secondary}; font-size: 12px; }}
    QLabel#title {{ font-size: 15px; font-weight: 600; }}
    QFrame#toolbar {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: 12px; }}
    QPushButton {{
        background: {t.panel}; color: {t.text}; border: 1px solid {t.border};
        border-radius: 7px; padding: 6px 14px; font-size: 13px;
    }}
    QPushButton:hover {{ background: {t.control}; }}
    QPushButton:pressed {{ background: {t.border}; }}
    QPushButton:disabled {{ color: {t.secondary}; }}
    QPushButton#primary {{ background: {ACCENT}; color: white; border: none; font-weight: 600; padding: 6px 18px; }}
    QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
    QPushButton#primary:disabled {{ background: {t.control}; color: {t.secondary}; }}
    QPushButton#icon {{ padding: 4px 10px; font-size: 16px; }}
    QWidget#segbox {{ background: {t.control}; border-radius: 8px; }}
    QPushButton#seg {{
        background: transparent; border: none; border-radius: 6px; padding: 4px 12px; font-size: 13px;
        color: {t.text};
    }}
    QPushButton#seg:hover {{ background: {t.border}; }}
    QPushButton#seg:checked {{ background: {t.control_checked}; font-weight: 600; border: 1px solid {t.border}; }}
    QPushButton#card {{
        background: {t.panel}; border: 1px solid {t.border}; border-radius: 12px;
        padding: 12px 10px; text-align: center; font-size: 13px;
    }}
    QPushButton#card:hover {{ border: 1px solid {ACCENT}; }}
    QSlider::groove:horizontal {{ height: 4px; background: {t.control}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
    QSlider::handle:horizontal {{
        background: white; border: 1px solid rgba(0,0,0,0.18); width: 16px; height: 16px;
        margin: -7px 0; border-radius: 8px;
    }}
    QProgressBar {{ background: {t.control}; border: none; border-radius: 3px; height: 6px; max-height: 6px; }}
    QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
    QMessageBox {{ background: {t.window}; }}
    """


def apply(qapp: QApplication) -> None:
    qapp.setStyle("Fusion")
    t = current()
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(t.window))
    pal.setColor(QPalette.WindowText, QColor(t.text))
    pal.setColor(QPalette.Base, QColor(t.panel))
    pal.setColor(QPalette.AlternateBase, QColor(t.window))
    pal.setColor(QPalette.Text, QColor(t.text))
    pal.setColor(QPalette.Button, QColor(t.panel))
    pal.setColor(QPalette.ButtonText, QColor(t.text))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ToolTipBase, QColor(t.panel))
    pal.setColor(QPalette.ToolTipText, QColor(t.text))
    qapp.setPalette(pal)
    f = QFont(qapp.font())
    f.setPixelSize(13)
    qapp.setFont(f)
    qapp.setStyleSheet(qss(t))


def taskbar_dark() -> bool:
    """Windows: тёмная ли панель задач (у неё своя настройка, отдельно от окон)."""
    import sys

    if sys.platform.startswith("win"):
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return winreg.QueryValueEx(k, "SystemUsesLightTheme")[0] == 0
        except OSError:
            return True
    return is_dark()


def app_icon():
    from PySide6.QtGui import QIcon

    from ..core.paths import resource

    return QIcon(str(resource("icon_dark.png" if is_dark() else "icon.png")))


def tray_icon():
    import sys

    from PySide6.QtGui import QIcon

    from ..core.paths import resource

    if sys.platform == "darwin":
        icon = QIcon(str(resource("tray_mac.png")))
        icon.setIsMask(True)  # шаблон: macOS сама красит значок под светлую/тёмную строку меню
        return icon
    return QIcon(str(resource("tray_dark.png" if taskbar_dark() else "tray_light.png")))
