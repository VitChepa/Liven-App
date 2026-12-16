"""Скрыть области: размытие, пикселизация, чёрная плашка. Поиск лиц."""
from typing import List, Tuple

import cv2
import numpy as np

from .common import Job, log
from .tools import download_model, model_path, model_ready

Rect = Tuple[int, int, int, int]  # x, y, w, h
MODES = ("blur", "pixel", "black")


def apply(img: np.ndarray, rects: List[Rect], mode: str, strength: int) -> np.ndarray:
    """img — BGR или BGRA uint8. strength 1..100."""
    out = img.copy()
    H, W = out.shape[:2]
    for x, y, w, h in rects:
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(W, int(x + w)), min(H, int(y + h))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        roi = out[y0:y1, x0:x1]
        side = max(x1 - x0, y1 - y0)
        if mode == "black":
            roi[..., :3] = 0
        elif mode == "pixel":
            blocks = max(2, int(round(40 - strength * 0.37)))  # сила 100 → ~3 квадрата
            bw = max(1, (x1 - x0) * blocks // side)
            bh = max(1, (y1 - y0) * blocks // side)
            small = cv2.resize(roi, (bw, bh), interpolation=cv2.INTER_AREA)
            roi[:] = cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST)
        else:
            k = max(3, int(side * (0.05 + strength / 100 * 0.45))) | 1
            # Большое ядро считаем на уменьшенной копии: быстро и выглядит так же.
            f = max(1, k // 31)
            if f > 1:
                small = cv2.resize(roi, ((x1 - x0) // f or 1, (y1 - y0) // f or 1), interpolation=cv2.INTER_AREA)
                kk = max(3, k // f) | 1
                small = cv2.GaussianBlur(small, (kk, kk), 0)
                small = cv2.GaussianBlur(small, (kk, kk), 0)
                roi[:] = cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)
            else:
                roi[:] = cv2.GaussianBlur(cv2.GaussianBlur(roi, (k, k), 0), (k, k), 0)
    return out


def _expand(r, W, H, pad=0.18) -> Rect:
    x, y, w, h = r
    dx, dy = w * pad, h * pad
    x0, y0 = max(0, x - dx), max(0, y - dy * 1.4)
    x1, y1 = min(W, x + w + dx), min(H, y + h + dy)
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)


def find_faces(img: np.ndarray, job: Job) -> List[Rect]:
    """YuNet (докачивается один раз, 0,3 МБ); без интернета — встроенный в OpenCV Haar."""
    bgr = img[..., :3].copy()
    H, W = bgr.shape[:2]
    try:
        if not model_ready("yunet"):
            download_model("yunet", job)
        scale = min(1.0, 1600 / max(W, H))
        small = cv2.resize(bgr, (int(W * scale), int(H * scale))) if scale < 1 else bgr
        det = cv2.FaceDetectorYN.create(str(model_path("yunet")), "", (small.shape[1], small.shape[0]), 0.6, 0.3, 5000)
        _, faces = det.detect(small)
        rects = []
        if faces is not None:
            for f in faces:
                x, y, w, h = (f[:4] / scale).tolist()
                rects.append(_expand((x, y, w, h), W, H))
        return rects
    except Exception as e:
        log(f"YuNet: {e}")
    try:
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        found = cascade.detectMultiScale(gray, 1.1, 5, minSize=(max(24, W // 60), max(24, W // 60)))
        return [_expand(tuple(r), W, H) for r in found]
    except Exception as e:
        log(f"Haar: {e}")
        return []
