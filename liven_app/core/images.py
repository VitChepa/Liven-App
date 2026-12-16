"""Картинки: открыть что угодно (включая HEIC с айфона), сохранить в нужный формат, собрать PDF."""
from pathlib import Path
from typing import List

from PIL import Image, ImageOps

from .common import Job, UserError, natural_key, result_path

IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "heic", "heif", "avif", "bmp", "tif", "tiff", "gif", "ico", "jfif"}

_heif_ready = False


def _ensure_plugins() -> None:
    global _heif_ready
    if _heif_ready:
        return
    _heif_ready = True
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        if hasattr(pillow_heif, "register_avif_opener"):
            try:
                pillow_heif.register_avif_opener()
            except Exception:
                pass
    except Exception:
        pass


def open_image(path: Path) -> Image.Image:
    _ensure_plugins()
    try:
        im = Image.open(path)
        im.load()
    except Exception:
        raise UserError(f"Не получилось открыть картинку «{path.name}».")
    return ImageOps.exif_transpose(im)


def _flatten(im: Image.Image, color=(255, 255, 255)) -> Image.Image:
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, color)
        bg.paste(im, mask=im.getchannel("A"))
        return bg
    return im.convert("RGB")


def save_as(im: Image.Image, dst: Path, fmt: str) -> None:
    _ensure_plugins()
    fmt = fmt.lower()
    if fmt in ("jpg", "jpeg"):
        _flatten(im).save(dst, "JPEG", quality=92, optimize=True, progressive=True)
    elif fmt == "png":
        im = im if im.mode in ("RGB", "RGBA", "L", "LA", "P") else im.convert("RGBA")
        im.save(dst, "PNG")
    elif fmt == "webp":
        im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
        im.save(dst, "WEBP", quality=88, method=5)
    elif fmt == "avif":
        im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
        try:
            im.save(dst, "AVIF", quality=70)
        except Exception:
            raise UserError("Сохранение в AVIF не поддерживается этой сборкой.")
    elif fmt == "heic":
        try:
            im.convert("RGB").save(dst, "HEIF", quality=85)
        except Exception:
            raise UserError("Сохранение в HEIC не поддерживается этой сборкой.")
    else:
        raise UserError(f"Формат {fmt} не поддерживается")


def convert(src: Path, fmt: str, out_dir: Path, job: Job) -> Path:
    im = open_image(src)
    label = "" if src.suffix.lower().lstrip(".") != fmt else "копия"
    dst = result_path(out_dir, src, label, fmt)
    save_as(im, dst, fmt)
    return dst


def images_to_pdf_pages(paths: List[Path], dst: Path) -> None:
    pages = [_flatten(open_image(p)) for p in paths]
    if not pages:
        raise UserError("Нет картинок для PDF.")
    pages[0].save(dst, "PDF", save_all=True, append_images=pages[1:], resolution=150.0)


def sort_files(paths: List[Path]) -> List[Path]:
    return sorted(paths, key=natural_key)
