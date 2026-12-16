"""Запуск вместе с системой: ключ Run в реестре (Windows) или LaunchAgent (macOS)."""
import sys
from pathlib import Path

from .paths import IS_MAC, IS_WIN

NAME = "LivenApp"
PLIST = Path.home() / "Library" / "LaunchAgents" / "ru.live-n.livenapp.plist"


def _command() -> list:
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        if IS_MAC and ".app/Contents/MacOS" in str(exe):
            return ["/usr/bin/open", str(exe.parents[2])]
        return [str(exe)]
    return [sys.executable, str(Path(__file__).resolve().parents[2] / "run.py")]


def supported() -> bool:
    return IS_WIN or IS_MAC


def is_enabled() -> bool:
    if IS_WIN:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, NAME)
                return True
        except OSError:
            return False
    if IS_MAC:
        return PLIST.exists()
    return False


def set_enabled(on: bool) -> None:
    if IS_WIN:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as k:
            if on:
                cmd = " ".join(f'"{c}"' for c in _command())
                winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, NAME)
                except OSError:
                    pass
    elif IS_MAC:
        if on:
            args = "".join(f"<string>{c}</string>" for c in _command())
            PLIST.parent.mkdir(parents=True, exist_ok=True)
            PLIST.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                '<plist version="1.0"><dict>'
                f"<key>Label</key><string>ru.live-n.livenapp</string>"
                f"<key>ProgramArguments</key><array>{args}</array>"
                "<key>RunAtLoad</key><true/></dict></plist>\n", "utf-8")
        else:
            PLIST.unlink(missing_ok=True)
