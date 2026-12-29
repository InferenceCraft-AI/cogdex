"""Pictures of a document's pages. All files are made here."""

import io
import subprocess
import threading

import pytest
from PIL import Image

from cogdex import preview


def pdf(pages: int = 1, rotate: int = 0) -> bytes:
    """A 200 x 100 page with a black square in its bottom left corner."""
    draw = b"0 0 0 rg 0 0 40 40 re f"
    kids = b" ".join(b"%d 0 R" % (3 + i) for i in range(pages))
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[%s]/Count %d>>" % (kids, pages)]
    objects += [
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 100]/Rotate %d/Contents %d 0 R>>"
        % (rotate, 3 + pages)
    ] * pages
    objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(draw), draw))
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)


def shown(path, number=1) -> Image.Image:
    return Image.open(io.BytesIO(preview.page_jpeg(path, number))).convert("L")


def corners(image) -> str:
    """Dark corners, clockwise from the top left: "0001" is the bottom left."""
    w, h = image.size
    points = [(20, 20), (w - 20, 20), (w - 20, h - 20), (20, h - 20)]
    return "".join(str(int(image.getpixel(p) < 100)) for p in points)


@pytest.mark.parametrize(
    ("rotate", "size", "dark"),
    [(0, (1800, 900), "0001"), (90, (900, 1800), "1000"), (180, (1800, 900), "0100"), (270, (900, 1800), "0010")],
)
def test_a_pdf_page_is_drawn_the_right_way_up(tmp_path, rotate, size, dark):
    path = tmp_path / "a.pdf"
    path.write_bytes(pdf(rotate=rotate))
    image = shown(path)
    assert image.size == size
    assert corners(image) == dark


def test_a_sideways_photo_is_turned(tmp_path):
    photo = Image.new("RGB", (400, 200), "white")
    photo.paste("black", (0, 0, 80, 80))
    exif = Image.Exif()
    exif[0x0112] = 6  # held upright: turn a quarter clockwise
    photo.save(tmp_path / "a.jpg", exif=exif)
    image = shown(tmp_path / "a.jpg")
    assert image.width < image.height
    assert corners(image) == "0100"


def test_an_iphone_photo_and_a_see_through_picture(tmp_path):
    photo = Image.new("RGB", (400, 200), "white")
    photo.save(tmp_path / "a.png")
    subprocess.run(
        ["/usr/bin/sips", "-s", "format", "heic", str(tmp_path / "a.png"), "--out", str(tmp_path / "a.heic")],
        check=True, capture_output=True,
    )
    assert corners(shown(tmp_path / "a.heic")) == "0000"
    Image.new("RGBA", (400, 200), (0, 0, 0, 0)).save(tmp_path / "b.png")
    assert corners(shown(tmp_path / "b.png")) == "0000"


def test_every_page_of_a_scan(tmp_path):
    frames = [Image.new("L", (300, 300), shade) for shade in (255, 0)]
    frames[0].save(tmp_path / "a.tiff", save_all=True, append_images=frames[1:])
    assert preview.describe(tmp_path / "a.tiff", None).pages == 2
    assert corners(shown(tmp_path / "a.tiff", 2)) == "1111"


def test_pages_drawn_at_the_same_time(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(pdf(pages=6))
    results = {}
    threads = [
        threading.Thread(target=lambda n=n: results.update({n: corners(shown(path, n))}))
        for n in range(1, 7)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == dict.fromkeys(range(1, 7), "0001")


def test_a_damaged_or_missing_file_says_so(tmp_path):
    for name in ("a.pdf", "a.jpg"):
        (tmp_path / name).write_bytes(b"not really")
        with pytest.raises(preview.PreviewError, match="damaged"):
            preview.page_jpeg(tmp_path / name, 1)
    with pytest.raises(preview.PreviewError, match="moved or deleted"):
        preview.page_jpeg(tmp_path / "gone.pdf", 1)
    (tmp_path / "b.pdf").write_bytes(pdf())
    with pytest.raises(preview.PreviewError, match="no such page"):
        preview.page_jpeg(tmp_path / "b.pdf", 2)
