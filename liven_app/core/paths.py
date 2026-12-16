"""Где программа хранит настройки, модели и результаты."""
import os
import sys
from pathlib import Path

APP_NAME = "LivenApp"
APP_TITLE = "Liven App"

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"


def data_dir() -> Path:
    if IS_WIN:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif IS_MAC:
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Path:
    d = data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tools_dir() -> Path:
    d = data_dir() / "tools"
    d.mkdir(parents=True, exist_ok=True)
    return d


def log_file() -> Path:
    return data_dir() / "log.txt"


def default_output_dir() -> Path:
    return Path.home() / "Documents" / APP_TITLE


def resource(name: str) -> Path:
    """Файл из папки assets: и при запуске из исходников, и из собранной программы."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent.parent))
    return base / "assets" / name
