"""Pictures of a document's pages, for looking at it inside the app.

macOS draws them, as Preview does: filled-in form fields, iPhone photos and sideways
scans come out right. pypdfium2 must not be used here. It is not safe to call from two
threads, and the folder may be being read at the same moment.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cogdex.memory.semantic import IMAGE_SUFFIXES, SemanticMemory

# Sharp on a Retina screen at the panel's width, and enough to zoom into small print.
LONGEST_SIDE = 1800
MAX_TEXT = 200_000
JPEG_QUALITY = 0.85


class PreviewError(ValueError):
    """Why a document cannot be shown, in words for the user."""


@dataclass(frozen=True)
class Preview:
    kind: str  # "pages" or "text"
    pages: int = 0
    text: str = ""


def _url(path: Path):
    from Foundation import NSURL

    return NSURL.fileURLWithPath_(str(path))


def _pdf(path: Path):
    import Quartz

    document = Quartz.PDFDocument.alloc().initWithURL_(_url(path))
    if document is None:
        raise PreviewError("This PDF is damaged, so it can’t be shown here.")
    if document.isLocked():
        raise PreviewError("This PDF needs a password, so it can’t be shown here.")
    return document


def _image(path: Path):
    import Quartz

    source = Quartz.CGImageSourceCreateWithURL(_url(path), None)
    if source is None or not Quartz.CGImageSourceGetCount(source):
        raise PreviewError("This photo is damaged, so it can’t be shown here.")
    return source


def _image_pages(path: Path, source) -> int:
    import Quartz

    # A scanner saves several pages in one TIFF. Extra pictures in a photo are not pages.
    return Quartz.CGImageSourceGetCount(source) if path.suffix.lower() in {".tif", ".tiff"} else 1


def describe(path: Path, memory: SemanticMemory) -> Preview:
    import objc

    if not path.is_file():
        raise PreviewError("This file has been moved or deleted.")
    suffix = path.suffix.lower()
    with objc.autorelease_pool():
        if suffix == ".pdf":
            return Preview("pages", pages=_pdf(path).pageCount())
        if suffix in IMAGE_SUFFIXES:
            return Preview("pages", pages=_image_pages(path, _image(path)))
    try:
        text = memory.read_text(path)
    except (OSError, ValueError, RuntimeError) as exc:
        raise PreviewError("This file can’t be shown here.") from exc
    return Preview("text", text=text[:MAX_TEXT])


def page_jpeg(path: Path, number: int) -> bytes:
    """Page ``number`` of a PDF or photo, counted from 1, as a JPEG."""
    import objc

    if not path.is_file():
        raise PreviewError("This file has been moved or deleted.")
    with objc.autorelease_pool():
        if path.suffix.lower() == ".pdf":
            return _jpeg(_draw_pdf_page(path, number))
        if path.suffix.lower() in IMAGE_SUFFIXES:
            return _jpeg(_draw_photo(path, number))
    raise PreviewError("This file has no pages to show.")


def _draw_pdf_page(path: Path, number: int):
    import Quartz

    document = _pdf(path)
    if not 1 <= number <= document.pageCount():
        raise PreviewError("There is no such page.")
    page = document.pageAtIndex_(number - 1)
    box = Quartz.kPDFDisplayBoxCropBox
    size = page.boundsForBox_(box).size
    width, height = size.width, size.height
    if page.rotation() % 180:
        width, height = height, width
    if width <= 0 or height <= 0:
        raise PreviewError("This page can’t be shown.")
    scale = LONGEST_SIDE / max(width, height)
    pixels = max(1, round(width * scale)), max(1, round(height * scale))
    context = _canvas(*pixels)
    Quartz.CGContextScaleCTM(context, scale, scale)
    page.drawWithBox_toContext_(box, context)
    return Quartz.CGBitmapContextCreateImage(context)


def _canvas(width: int, height: int):
    import Quartz

    context = Quartz.CGBitmapContextCreate(
        None, width, height, 8, 0, Quartz.CGColorSpaceCreateDeviceRGB(),
        Quartz.kCGImageAlphaNoneSkipLast,
    )
    if context is None:
        raise PreviewError("This page can’t be shown.")
    Quartz.CGContextSetRGBFillColor(context, 1, 1, 1, 1)
    Quartz.CGContextFillRect(context, Quartz.CGRectMake(0, 0, width, height))
    return context


def _draw_photo(path: Path, number: int):
    import Quartz

    source = _image(path)
    if not 1 <= number <= _image_pages(path, source):
        raise PreviewError("There is no such page.")
    picture = Quartz.CGImageSourceCreateThumbnailAtIndex(
        source,
        number - 1,
        {
            Quartz.kCGImageSourceCreateThumbnailFromImageAlways: True,
            Quartz.kCGImageSourceCreateThumbnailWithTransform: True,
            Quartz.kCGImageSourceThumbnailMaxPixelSize: LONGEST_SIDE,
        },
    )
    if picture is None:
        raise PreviewError("This photo is damaged, so it can’t be shown here.")
    # On white: a JPEG has no transparency, and see-through areas would turn black.
    width, height = Quartz.CGImageGetWidth(picture), Quartz.CGImageGetHeight(picture)
    context = _canvas(width, height)
    Quartz.CGContextDrawImage(context, Quartz.CGRectMake(0, 0, width, height), picture)
    return Quartz.CGBitmapContextCreateImage(context)


def _jpeg(image) -> bytes:
    import Quartz
    from Foundation import NSMutableData

    data = NSMutableData.data()
    target = Quartz.CGImageDestinationCreateWithData(data, "public.jpeg", 1, None)
    Quartz.CGImageDestinationAddImage(
        target, image, {Quartz.kCGImageDestinationLossyCompressionQuality: JPEG_QUALITY}
    )
    if not Quartz.CGImageDestinationFinalize(target):
        raise PreviewError("This page can’t be shown.")
    return bytes(data)
