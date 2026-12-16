"""Документы: Office ↔ PDF, страницы и слайды в картинки, склейка PDF."""
import shutil
import tempfile
from pathlib import Path
from typing import List

from . import images
from .common import Job, UserError, log, result_dir, result_path, run
from .paths import IS_WIN
from .tools import soffice

WORD_EXT = {"doc", "docx", "odt", "rtf"}
EXCEL_EXT = {"xls", "xlsx", "ods", "csv"}
SLIDES_EXT = {"ppt", "pptx", "odp", "key"}
OFFICE_EXT = WORD_EXT | EXCEL_EXT | SLIDES_EXT
PDF_EXT = {"pdf"}


class NeedLibreOffice(UserError):
    pass


def _office_to_pdf_tmp(src: Path, job: Job) -> Path:
    """Возвращает PDF во временной папке. Сначала LibreOffice, на Windows — ещё и MS Office."""
    tmp = Path(tempfile.mkdtemp())
    exe = soffice()
    if exe:
        job.progress(0.1, "Открываю документ в LibreOffice (первый раз до 20 секунд)")
        profile = tmp / "profile"
        r = run([exe, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore",
                 "--convert-to", "pdf", "--outdir", str(tmp), str(src)], job)
        out = tmp / (src.stem + ".pdf")
        if out.exists():
            return out
        log("soffice: " + r.stderr.decode("utf-8", "replace"))
    if IS_WIN:
        out = tmp / (src.stem + ".pdf")
        if _ms_office_to_pdf(src, out):
            return out
    if not exe:
        raise NeedLibreOffice("Для документов нужен бесплатный LibreOffice (≈350 МБ).")
    raise UserError(f"Не получилось перевести «{src.name}» в PDF.")


def _ms_office_to_pdf(src: Path, out: Path) -> bool:
    try:
        import win32com.client  # pywin32, только Windows
    except Exception:
        return False
    ext = src.suffix.lower().lstrip(".")
    try:
        if ext in WORD_EXT:
            app = win32com.client.DispatchEx("Word.Application")
            app.Visible = False
            doc = app.Documents.Open(str(src), ReadOnly=True)
            doc.SaveAs(str(out), FileFormat=17)
            doc.Close(False)
            app.Quit()
        elif ext in EXCEL_EXT:
            app = win32com.client.DispatchEx("Excel.Application")
            app.Visible = False
            wb = app.Workbooks.Open(str(src), ReadOnly=True)
            wb.ExportAsFixedFormat(0, str(out))
            wb.Close(False)
            app.Quit()
        elif ext in SLIDES_EXT:
            app = win32com.client.DispatchEx("PowerPoint.Application")
            pres = app.Presentations.Open(str(src), ReadOnly=True, WithWindow=False)
            pres.SaveAs(str(out), 32)
            pres.Close()
            app.Quit()
        return out.exists()
    except Exception as e:
        log(f"MS Office: {e}")
        return False


def office_to_pdf(src: Path, out_dir: Path, job: Job) -> Path:
    tmp_pdf = _office_to_pdf_tmp(src, job)
    dst = result_path(out_dir, src, "", "pdf")
    shutil.move(str(tmp_pdf), dst)
    return dst


def pdf_to_docx(src: Path, out_dir: Path, job: Job) -> Path:
    try:
        from pdf2docx import Converter
    except Exception:
        raise UserError("Модуль pdf2docx не установлен.")
    dst = result_path(out_dir, src, "", "docx")
    job.progress(0.05, "Перевожу PDF в Word (черновик: вёрстку стоит проверить)")
    cv = Converter(str(src))
    try:
        cv.convert(str(dst))
    finally:
        cv.close()
    return dst


def render_pdf(pdf: Path, folder: Path, fmt: str, job: Job, base: str, span=(0.0, 1.0)) -> List[Path]:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    n = len(doc)
    width = len(str(n))
    out = []
    a, b = span
    for i in range(n):
        job.check()
        page = doc[i]
        scale = 2.0 if max(page.get_size()) < 1500 else 1.0  # ~144 dpi для А4 и слайдов
        im = page.render(scale=scale).to_pil()
        p = folder / f"{base} {str(i + 1).zfill(width)}.{fmt}"
        images.save_as(im, p, fmt)
        out.append(p)
        job.progress(a + (b - a) * (i + 1) / n, f"Страница {i + 1} из {n}")
    doc.close()
    return out


def to_page_images(src: Path, fmt: str, out_dir: Path, job: Job) -> Path:
    """PDF, презентация или документ → папка с картинками по страницам/слайдам."""
    ext = src.suffix.lower().lstrip(".")
    pdf = src if ext == "pdf" else _office_to_pdf_tmp(src, job)
    folder = result_dir(out_dir, src.stem)
    render_pdf(pdf, folder, fmt, job, src.stem, (0.3 if pdf is not src else 0.0, 1.0))
    return folder


def one_pdf(paths: List[Path], out_dir: Path, job: Job) -> Path:
    """Склеить PDF, картинки и документы в один PDF по порядку имён."""
    from pypdf import PdfWriter

    paths = images.sort_files(paths)
    writer = PdfWriter()
    tmp = Path(tempfile.mkdtemp())
    batch: List[Path] = []

    def flush_images():
        if batch:
            p = tmp / f"img{len(list(tmp.iterdir()))}.pdf"
            images.images_to_pdf_pages(batch, p)
            writer.append(str(p))
            batch.clear()

    for i, p in enumerate(paths):
        job.check()
        job.progress(i / len(paths), f"Добавляю {p.name}")
        ext = p.suffix.lower().lstrip(".")
        if ext in images.IMAGE_EXT:
            batch.append(p)
            continue
        flush_images()
        if ext == "pdf":
            writer.append(str(p))
        elif ext in OFFICE_EXT:
            writer.append(str(_office_to_pdf_tmp(p, job)))
        else:
            raise UserError(f"«{p.name}» нельзя добавить в PDF.")
    flush_images()
    first = paths[0]
    dst = result_path(out_dir, first, "вместе", "pdf")
    with open(dst, "wb") as f:
        writer.write(f)
    return dst
