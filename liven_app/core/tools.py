"""Поиск внешних программ (ffmpeg, LibreOffice) и докачка моделей."""
import shutil
import ssl
import urllib.request
from pathlib import Path
from typing import Optional

from .common import Cancelled, Job, UserError
from .paths import IS_MAC, IS_WIN, models_dir, tools_dir

LIBREOFFICE_PAGE = "https://ru.libreoffice.org/download/"

MODELS = {
    # Нейросеть для удаления фона (ISNet, та же, что в Tulka). ~170 МБ, качается один раз.
    "isnet": ("isnet-general-use.onnx",
              "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx",
              "≈170 МБ"),
    # Поиск лиц (YuNet из OpenCV). ~0,3 МБ.
    "yunet": ("face_detection_yunet_2023mar.onnx",
              "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
              "≈0,3 МБ"),
}


def ffmpeg() -> str:
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    local = tools_dir() / exe
    if local.exists():
        return str(local)
    try:
        import imageio_ffmpeg  # приходит вместе с программой

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    for p in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if Path(p).exists():
            return p
    raise UserError("Не найден ffmpeg — без него видео не обработать.")


def soffice() -> Optional[str]:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    candidates = []
    if IS_WIN:
        candidates = [r"C:\Program Files\LibreOffice\program\soffice.exe",
                      r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"]
    elif IS_MAC:
        candidates = ["/Applications/LibreOffice.app/Contents/MacOS/soffice",
                      str(Path.home() / "Applications/LibreOffice.app/Contents/MacOS/soffice")]
    for c in candidates:
        if Path(c).exists():
            return c
    return None


def model_path(key: str) -> Path:
    return models_dir() / MODELS[key][0]


def model_ready(key: str) -> bool:
    p = model_path(key)
    return p.exists() and p.stat().st_size > 1000


def _ssl_contexts():
    """Сначала сертификаты certifi, потом системные (бывает нужно в корпоративных сетях)."""
    try:
        import certifi

        yield ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    yield ssl.create_default_context()


def _open(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "LivenApp"})
    last = None
    for ctx in _ssl_contexts():
        try:
            return urllib.request.urlopen(req, context=ctx, timeout=60)
        except Exception as e:
            last = e
            if "CERTIFICATE" not in str(e).upper():
                break
    raise last


def download_model(key: str, job: Job) -> Path:
    name, url, _ = MODELS[key]
    dest = models_dir() / name
    if model_ready(key):
        return dest
    tmp = dest.with_suffix(".part")
    try:
        with _open(url) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                job.check()
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if total:
                    job.progress(done / total, f"Скачиваю модель: {done >> 20} из {total >> 20} МБ")
        tmp.replace(dest)
        return dest
    except Cancelled:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise UserError(f"Не получилось скачать модель: {e}. Проверь интернет и попробуй ещё раз.")
