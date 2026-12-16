"""Видео через ffmpeg: конвертация, сжатие, кроп/поворот, звук."""
import re
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .common import Cancelled, Job, UserError, log, popen_kwargs, result_path
from .paths import IS_WIN
from .tools import ffmpeg

VIDEO_EXT = {"mp4", "mov", "m4v", "mkv", "webm", "avi", "wmv", "flv", "3gp", "mts", "m2ts", "mpg", "mpeg", "gif"}


@dataclass
class VideoInfo:
    duration: float
    width: int
    height: int
    has_audio: bool


def probe(path: Path) -> VideoInfo:
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, **popen_kwargs())
    err = r.stderr.decode("utf-8", "replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    w = h = 0
    vm = re.search(r"Stream #.*?Video:.*?(\d{2,5})x(\d{2,5})", err)
    if vm:
        w, h = int(vm.group(1)), int(vm.group(2))
        # Повёрнутое на телефоне видео: ffmpeg сам его развернёт, размеры меняются местами.
        rot = re.search(r"(?:rotate\s*:\s*|rotation of )(-?\d+(?:\.\d+)?)", err)
        if rot and abs(round(float(rot.group(1)))) % 180 == 90:
            w, h = h, w
    if not w:
        raise UserError(f"Не похоже на видео: {path.name}")
    return VideoInfo(duration, w, h, "Audio:" in err)


def _run(args: list, job: Job, duration: float, span=(0.0, 1.0), text="Обрабатываю видео") -> None:
    cmd = [ffmpeg(), "-hide_banner", "-y", "-progress", "pipe:1", "-nostats", *args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **popen_kwargs())
    tail: list = []

    def drain():
        for line in proc.stderr:
            tail.append(line.decode("utf-8", "replace"))
            del tail[:-30]

    t = threading.Thread(target=drain, daemon=True)
    t.start()
    a, b = span
    for raw in proc.stdout:
        if job.cancel_event.is_set():
            proc.kill()
            proc.wait()
            raise Cancelled()
        line = raw.decode("ascii", "replace").strip()
        if line.startswith("out_time_us=") and duration > 0:
            try:
                sec = int(line.split("=", 1)[1]) / 1e6
                job.progress(a + (b - a) * min(1.0, sec / duration), text)
            except ValueError:
                pass
    proc.wait()
    t.join(timeout=2)
    if job.cancel_event.is_set():
        raise Cancelled()
    if proc.returncode != 0:
        log("ffmpeg: " + " ".join(cmd) + "\n" + "".join(tail))
        raise UserError("ffmpeg не справился с файлом. Подробности в журнале.")


H264 = ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p"]
AAC = ["-c:a", "aac", "-b:a", "160k"]


def convert(src: Path, fmt: str, out_dir: Path, job: Job) -> Path:
    info = probe(src)
    dst = result_path(out_dir, src, "", fmt) if src.suffix.lower() != "." + fmt else result_path(out_dir, src, "копия", fmt)
    even = ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    if fmt in ("mp4", "mov"):
        args = ["-i", str(src), *even, *H264, "-crf", "20", *AAC, "-movflags", "+faststart", str(dst)]
    elif fmt == "webm":
        args = ["-i", str(src), *even, "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1",
                "-deadline", "good", "-cpu-used", "4", "-c:a", "libopus", "-b:a", "128k", str(dst)]
    else:
        raise UserError(f"Формат {fmt} не поддерживается")
    _run(args, job, info.duration, text=f"Конвертирую в {fmt.upper()}")
    return dst


def extract_mp3(src: Path, out_dir: Path, job: Job) -> Path:
    info = probe(src)
    if not info.has_audio:
        raise UserError(f"В «{src.name}» нет звука.")
    dst = result_path(out_dir, src, "звук", "mp3")
    _run(["-i", str(src), "-vn", "-c:a", "libmp3lame", "-q:a", "2", str(dst)], job, info.duration,
         text="Вытаскиваю звук")
    return dst


def mute(src: Path, out_dir: Path, job: Job) -> Path:
    info = probe(src)
    dst = result_path(out_dir, src, "без звука", src.suffix.lstrip(".") or "mp4")
    _run(["-i", str(src), "-map", "0:v", "-c", "copy", "-an", str(dst)], job, info.duration, text="Убираю звук")
    return dst


def compress_to_size(src: Path, target_mb: float, out_dir: Path, job: Job) -> Path:
    """Два прохода, чтобы точно влезть в размер (для мессенджеров, почты, рекламных кабинетов)."""
    info = probe(src)
    if info.duration <= 0:
        raise UserError("Не удалось узнать длительность видео.")
    current_mb = src.stat().st_size / 1048576
    if current_mb <= target_mb:
        raise UserError(f"«{src.name}» уже меньше {target_mb:g} МБ ({current_mb:.1f} МБ).")
    audio_k = 96 if info.has_audio else 0
    total_k = target_mb * 8 * 1024 * 0.95 / info.duration  # кбит/с с запасом на контейнер
    video_k = int(total_k - audio_k)
    if video_k < 120:
        raise UserError(f"Видео слишком длинное, чтобы уместить его в {target_mb:g} МБ с нормальным качеством.")
    # Чем меньше битрейт, тем меньше разрешение: иначе будет каша из квадратов.
    short = min(info.width, info.height)
    cap = 1080 if video_k > 2500 else 720 if video_k > 900 else 540 if video_k > 450 else 360
    cap = min(cap, short)
    if info.width >= info.height:
        scale = f"scale=-2:{cap - cap % 2}"
    else:
        scale = f"scale={cap - cap % 2}:-2"
    dst = result_path(out_dir, src, f"{target_mb:g} МБ", "mp4")
    with tempfile.TemporaryDirectory() as tmp:
        passlog = str(Path(tmp) / "pass")
        null = "NUL" if IS_WIN else "/dev/null"
        common = ["-i", str(src), "-vf", scale, *H264, "-b:v", f"{video_k}k", "-passlogfile", passlog]
        _run([*common, "-pass", "1", "-an", "-f", "mp4", null], job, info.duration, (0, 0.5), "Сжимаю: проход 1 из 2")
        audio = ["-c:a", "aac", "-b:a", f"{audio_k}k"] if audio_k else ["-an"]
        _run([*common, "-pass", "2", *audio, "-movflags", "+faststart", str(dst)], job, info.duration, (0.5, 1),
             "Сжимаю: проход 2 из 2")
    return dst


def compress_quality(src: Path, height: int, out_dir: Path, job: Job) -> Path:
    info = probe(src)
    short = min(info.width, info.height)
    h = min(height, short)
    scale = f"scale=-2:{h - h % 2}" if info.width >= info.height else f"scale={h - h % 2}:-2"
    dst = result_path(out_dir, src, f"{height}p", "mp4")
    _run(["-i", str(src), "-vf", scale, *H264, "-crf", "23", *AAC, "-movflags", "+faststart", str(dst)], job,
         info.duration, text=f"Сжимаю до {height}p")
    return dst


def frame(src: Path, at: Optional[float] = None) -> Path:
    """Один кадр в PNG для превью в редакторе."""
    info = probe(src)
    t = at if at is not None else info.duration * 0.3
    out = Path(tempfile.mkdtemp()) / "frame.png"
    subprocess.run([ffmpeg(), "-hide_banner", "-y", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", str(out)],
                   capture_output=True, **popen_kwargs())
    if not out.exists():
        subprocess.run([ffmpeg(), "-hide_banner", "-y", "-i", str(src), "-frames:v", "1", str(out)],
                       capture_output=True, **popen_kwargs())
    if not out.exists():
        raise UserError("Не удалось взять кадр из видео.")
    return out


TRANSPOSE = {0: [], 90: ["transpose=1"], 180: ["transpose=1", "transpose=1"], 270: ["transpose=2"]}


def crop_rotate(src: Path, rotation: int, crop: Optional[tuple], label: str, out_dir: Path, job: Job) -> Path:
    """rotation: 0/90/180/270 по часовой; crop: (x, y, w, h) в координатах уже повёрнутого кадра."""
    info = probe(src)
    filters = list(TRANSPOSE[rotation % 360])
    if crop:
        x, y, w, h = (int(v) for v in crop)
        w, h, x, y = w - w % 2, h - h % 2, x - x % 2, y - y % 2
        filters.append(f"crop={w}:{h}:{x}:{y}")
    if not filters:
        raise UserError("Ничего не изменилось.")
    dst = result_path(out_dir, src, label, "mp4")
    audio = AAC if info.has_audio else ["-an"]
    _run(["-i", str(src), "-vf", ",".join(filters), *H264, "-crf", "18", *audio, "-movflags", "+faststart", str(dst)],
         job, info.duration, text="Кадрирую видео")
    return dst
