"""Extract the text of every loaded document, page by page, into the `pages` table.

- PDF: one row per page, using PyMuPDF.
- Web page: one row with the main content only (menus, sidebars and footers removed).
- Word (.docx): one row with all paragraphs and tables.

A PDF page with no text layer (a scanned image) is saved with empty text so the OCR step
can find it later. Documents that already have pages are skipped, so this is safe to re-run.

    uv run python -m unidesk.extract
"""

import re
from pathlib import Path

import docx
import pymupdf
from bs4 import BeautifulSoup
from sqlalchemy import select

from unidesk.config import settings
from unidesk.db import Document, Page, Session

# A page with less text than this is treated as scanned and left for OCR.
MIN_TEXT_CHARS = 20

# Parts of a web page that are not the page's own content.
NOISE_TAGS = ["script", "style", "noscript", "header", "nav", "footer", "aside", "form", "iframe"]

# Sections of the CBIT site to drop: left-hand menus, the "social" banner, the old 2022
# admissions popup (.pum) and the events/circulars sidebar repeated on every student page.
# Note that .box-menu is kept, because it holds real links (e.g. on the Admissions page).
NOISE_SECTIONS = ".adm-leftmenu, .menu, .ban-social, .pum, .deadlines"


def clean(text: str) -> str:
    """Collapse runs of spaces and blank lines."""
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def pdf_pages(path: Path) -> list[str]:
    with pymupdf.open(path) as pdf:
        return [clean(page.get_text()) for page in pdf]


def html_page(path: Path) -> str:
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    for tag in soup(NOISE_TAGS):
        tag.decompose()
    basic_text = clean((soup.body or soup).get_text("\n"))

    for tag in soup.select(NOISE_SECTIONS):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = clean(main.get_text("\n"))

    # If the section filter removed nearly everything, keep the basic version instead.
    return text if len(text) >= MIN_TEXT_CHARS else basic_text


def docx_page(path: Path) -> str:
    document = docx.Document(str(path))
    lines = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    return clean("\n".join(lines))


def extract_document(doc: Document) -> list[str]:
    path = settings.data_dir / doc.file_path
    if doc.doc_type == "pdf":
        return pdf_pages(path)
    if doc.doc_type == "html":
        return [html_page(path)]
    if doc.doc_type == "docx":
        return [docx_page(path)]
    return []


def extract_all() -> None:
    done = failed = scanned = 0
    with Session() as session:
        has_pages = select(Page.document_id).distinct()
        docs = session.scalars(select(Document).where(Document.id.not_in(has_pages))).all()
        print(f"{len(docs)} documents to extract")

        for doc in docs:
            try:
                texts = extract_document(doc)
            except Exception as error:  # noqa: BLE001 - a broken file should not stop the run
                print(f"failed: {doc.file_path}: {error}")
                failed += 1
                continue

            for page_no, text in enumerate(texts, start=1):
                if len(text) < MIN_TEXT_CHARS:
                    text = ""
                    scanned += 1
                session.add(Page(document_id=doc.id, page_no=page_no, text=text))
            session.commit()
            done += 1

    print(f"extracted {done} documents, {failed} failed, {scanned} pages need OCR")


if __name__ == "__main__":
    extract_all()
