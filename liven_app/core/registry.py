"""Что показывать на колесе для перетаскиваемых файлов."""
from dataclasses import dataclass
from pathlib import Path
from typing import List

from .docs import EXCEL_EXT, PDF_EXT, SLIDES_EXT, WORD_EXT
from .images import IMAGE_EXT
from .video import VIDEO_EXT

FORMATS = "formats"  # Shift
TOOLS = "tools"      # Ctrl


@dataclass(frozen=True)
class Item:
    id: str
    label: str
    hint: str = ""


def kind(p: Path) -> str:
    ext = p.suffix.lower().lstrip(".")
    if ext == "gif":
        return "image"
    if ext in IMAGE_EXT:
        return "image"
    if ext in VIDEO_EXT:
        return "video"
    if ext in PDF_EXT:
        return "pdf"
    if ext in SLIDES_EXT:
        return "slides"
    if ext in WORD_EXT:
        return "word"
    if ext in EXCEL_EXT:
        return "excel"
    return "other"


def _for_kind(k: str, wheel: str, many: bool) -> List[Item]:
    if wheel == FORMATS:
        if k == "image":
            return [Item("img:png", "PNG"), Item("img:jpg", "JPG"), Item("img:webp", "WEBP"),
                    Item("img:heic", "HEIC"), Item("img:avif", "AVIF"),
                    Item("onepdf", "Один PDF") if many else Item("onepdf", "PDF")]
        if k == "video":
            return [Item("vid:mp4", "MP4"), Item("vid:mov", "MOV"), Item("vid:webm", "WEBM"),
                    Item("vid:mp3", "MP3", "только звук")]
        if k in ("word", "excel"):
            return [Item("doc:pdf", "PDF")] + ([Item("onepdf", "Один PDF")] if many else [])
        if k == "slides":
            return [Item("doc:pdf", "PDF"), Item("pages:png", "PNG", "по слайдам"),
                    Item("pages:jpg", "JPG", "по слайдам")] + ([Item("onepdf", "Один PDF")] if many else [])
        if k == "pdf":
            return [Item("pdf:docx", "Word", "черновик"), Item("pages:png", "PNG", "по страницам"),
                    Item("pages:jpg", "JPG", "по страницам")] + ([Item("onepdf", "Один PDF")] if many else [])
    else:
        if k == "image":
            return [Item("ed:removebg", "Убрать фон"), Item("ed:redact", "Скрыть области")]
        if k == "video":
            return [Item("dlg:compress", "Сжать"), Item("ed:crop", "Кадр 9:16", "и поворот"),
                    Item("vid:mute", "Без звука")]
        if k == "pdf" and many:
            return [Item("onepdf", "Склеить PDF")]
    return []


def items_for(paths: List[Path], wheel: str) -> List[Item]:
    if not paths:
        return []
    kinds = {kind(p) for p in paths}
    many = len(paths) > 1
    if "other" in kinds:
        return []
    if len(kinds) == 1:
        return _for_kind(kinds.pop(), wheel, many)
    # Разные типы вместе: общий у них только «Один PDF» (кроме видео).
    if wheel == FORMATS and "video" not in kinds:
        return [Item("onepdf", "Один PDF")]
    return []
