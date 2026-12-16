"""Удаление фона локальной нейросетью ISNet (работает без интернета после первой загрузки модели)."""
import threading

import cv2
import numpy as np

from .common import Job
from .tools import download_model

_session = None
_lock = threading.Lock()

BACKGROUNDS = ("transparent", "white", "black", "blur")


def _get_session(job: Job):
    global _session
    with _lock:
        if _session is None:
            path = download_model("isnet", job)
            job.progress(0.0, "Загружаю нейросеть")
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            _session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        return _session


def mask(rgb: np.ndarray, job: Job) -> np.ndarray:
    """rgb uint8 HxWx3 → маска uint8 HxW (255 = объект)."""
    sess = _get_session(job)
    job.check()
    job.progress(0.3, "Отделяю объект от фона")
    H, W = rgb.shape[:2]
    x = cv2.resize(rgb, (1024, 1024), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
    x = x / max(float(x.max()), 1e-6)
    x = (x - 0.5) / 1.0
    x = x.transpose(2, 0, 1)[None]
    inp = sess.get_inputs()[0].name
    pred = sess.run(None, {inp: x})[0][0, 0]
    pred = (pred - pred.min()) / max(float(pred.max() - pred.min()), 1e-6)
    m = cv2.resize((pred * 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LANCZOS4)
    job.progress(1.0, "Готово")
    return m


def compose(rgb: np.ndarray, m: np.ndarray, bg: str) -> np.ndarray:
    """Возвращает RGBA (прозрачный фон) или RGB."""
    if bg == "transparent":
        return np.dstack([rgb, m])
    a = (m.astype(np.float32) / 255.0)[..., None]
    if bg == "white":
        back = np.full_like(rgb, 255)
    elif bg == "black":
        back = np.zeros_like(rgb)
    else:
        H, W = rgb.shape[:2]
        small = cv2.resize(rgb, (max(1, W // 4), max(1, H // 4)), interpolation=cv2.INTER_AREA)
        k = max(3, min(small.shape[:2]) // 12) | 1
        back = cv2.resize(cv2.GaussianBlur(small, (k, k), 0), (W, H), interpolation=cv2.INTER_LINEAR)
    return (rgb * a + back * (1 - a)).astype(np.uint8)
