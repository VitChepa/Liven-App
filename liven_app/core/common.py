"""Общие мелочи: имена результатов, отмена, прогресс, запуск внешних программ."""
import re
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional

from .paths import IS_WIN, log_file

Progress = Callable[[float, str], None]  # (0..1, подпись)


class Cancelled(Exception):
    pass


class UserError(Exception):
    """Ошибка, которую можно показать человеку как есть."""


class Job:
    """Передаётся в обработчики: прогресс и флаг отмены."""

    def __init__(self, progress: Optional[Progress] = None):
        self._progress = progress
        self.cancel_event = threading.Event()

    def progress(self, value: float, text: str = "") -> None:
        if self._progress:
            self._progress(max(0.0, min(1.0, value)), text)

    def check(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def result_path(out_dir: Path, src: Path, label: str, ext: str) -> Path:
    """«фото (сжато).jpg», а если занято — «фото (сжато) 2.jpg»."""
    ext = ext.lstrip(".").lower()
    stem = f"{src.stem} ({label})" if label else src.stem
    p = out_dir / f"{stem}.{ext}"
    n = 2
    while p.exists():
        p = out_dir / f"{stem} {n}.{ext}"
        n += 1
    return p


def result_dir(out_dir: Path, name: str) -> Path:
    p = out_dir / name
    n = 2
    while p.exists():
        p = out_dir / f"{name} {n}"
        n += 1
    p.mkdir(parents=True)
    return p


def popen_kwargs() -> dict:
    """Не показывать чёрное окно консоли на Windows."""
    if IS_WIN:
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def run(cmd: list, job: Optional[Job] = None, timeout: Optional[float] = None) -> subprocess.CompletedProcess:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **popen_kwargs())
    while True:
        try:
            out, err = proc.communicate(timeout=0.3)
            break
        except subprocess.TimeoutExpired:
            if job and job.cancel_event.is_set():
                proc.kill()
                proc.communicate()
                raise Cancelled()
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def log(text: str) -> None:
    try:
        with open(log_file(), "a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")
    except Exception:
        pass
