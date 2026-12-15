"""Read the text of scanned PDF pages with Tesseract OCR.

The extract step saves a scanned page with empty text. This step turns each of those
pages into an image, runs Tesseract on it and fills in the text. Every page it has tried
is marked `ocr=True`, even if it was blank, so this is safe to stop and re-run.

Tesseract must be installed and on the PATH.

    uv run python -m unidesk.ocr
"""

import subprocess

import pymupdf
from sqlalchemy import select

from unidesk.config import settings
from unidesk.db import Document, Page, Session
from unidesk.extract import clean

DPI = 300
# Layout mode 4 (one column of text in mixed sizes) keeps table rows on one line.
TESSERACT = ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "4"]


def ocr_page(doc: Document, page_no: int) -> str:
    with pymupdf.open(settings.data_dir / doc.file_path) as pdf:
        image = pdf[page_no - 1].get_pixmap(dpi=DPI, colorspace="gray").tobytes("png")
    result = subprocess.run(TESSERACT, input=image, capture_output=True, check=True)
    return clean(result.stdout.decode("utf-8"))


def ocr_all() -> None:
    blank = failed = 0
    with Session() as session:
        scanned = select(Page).where(Page.text == "", Page.ocr.is_(False)).order_by(Page.id)
        pages = session.scalars(scanned).all()
        print(f"{len(pages)} scanned pages to read")

        for count, page in enumerate(pages, start=1):
            try:
                page.text = ocr_page(page.document, page.page_no)
            except subprocess.CalledProcessError as error:
                print(f"failed: {page.document.file_path} page {page.page_no}: {error}")
                failed += 1
                continue
            page.ocr = True
            blank += page.text == ""
            session.commit()
            if count % 50 == 0:
                print(f"{count}/{len(pages)} done")

    print(f"read {len(pages) - failed} pages, {blank} of them blank, {failed} failed")


if __name__ == "__main__":
    ocr_all()
