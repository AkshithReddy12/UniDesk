"""Split page text into chunks small enough to embed and search.

Each chunk comes from a single page, so an answer can cite the exact page, and remembers
the heading it was found under (a course such as "22CHC02 FLUID MECHANICS", or a section
such as "XV. READMISSION"). A heading carries over to the next page until a new one starts.

Documents that already have chunks are skipped, so this is safe to re-run.

    uv run python -m unidesk.chunk
"""

import re
from collections import Counter

from sqlalchemy import select

from unidesk.db import Chunk, Document, Page, Session

MAX_CHARS = 1200  # usually 300 to 400 tokens; the embedding model reads at most 512
OVERLAP_CHARS = 150  # repeated from the previous chunk when a long section is split
MAX_HEADING = 150
MIN_CHARS = 50  # anything shorter is a stray page number or label

COURSE_CODE = re.compile(r"\d{2}[A-Z]{2,5} ?[A-Z]?\d{2,3}[A-Z]?")  # e.g. 22CHC02

# Capitalised labels found in every syllabus. They stay in the text but are not headings.
LABELS = re.compile(
    r"(UNIT|MODULE|COURSE|PRE-?REQUISITES?|(TEXT|REFERENCE) ?BOOKS?|REFERENCES|SUGGESTED|ONLINE"
    r"|WEB|E-?RESOURCES|LIST OF|LABORATORY|MODE OF|CIE|CO ?[-/–]|PO ?[-/–]|NOTE"
    r"|CHAITANYA BHARATHI|INSTITUTE OF TECHNOLOGY)"
)

# Cells of the course-outcome tables (CO1, PO 3, PSO2, 3, 2, -). Long runs are only noise.
MATRIX_CELL = re.compile(r"((CO|PO|PSO|PO/PSO|CO/PO) ?\d{0,2}|\d|-|\s)+")
MATRIX_RUN = 15


def is_heading(line: str) -> bool:
    """A short line in capitals with at least two real words, or e.g. "SEMESTER - IV"."""
    if len(line) > 100 or not line.isupper() or LABELS.match(line):
        return False
    return line.startswith("SEMESTER") or len(re.findall(r"[A-Z]{3,}", line)) >= 2


def course_headings(lines: list[str]) -> set[int]:
    """Positions of course codes that start a syllabus, i.e. are followed by a name in capitals.

    A page with many codes is a semester table, which should stay in one piece.
    """
    codes = [i for i, line in enumerate(lines) if COURSE_CODE.fullmatch(line)]
    if len(codes) > 2:
        return set()
    return {i for i in codes if i + 1 < len(lines) and lines[i + 1].isupper()}


def running_lines(pages: list[list[str]]) -> set[str]:
    """Headers and footers: lines at the top or bottom of at least a third of the pages."""
    if len(pages) < 4:
        return set()
    counts = Counter(line for lines in pages for line in set(lines[:3] + lines[-3:]))
    return {line for line, count in counts.items() if count >= len(pages) / 3}


def drop_matrices(lines: list[str]) -> list[str]:
    kept: list[str] = []
    run: list[str] = []
    for line in [*lines, ""]:
        if line and MATRIX_CELL.fullmatch(line):
            run.append(line)
            continue
        if len(run) < MATRIX_RUN:
            kept += run
        run = []
        if line:
            kept.append(line)
    return kept


def split_long(lines: list[str]) -> list[str]:
    """Join lines into texts of at most MAX_CHARS, each starting with a little overlap."""
    texts: list[str] = []
    current = ""
    for line in lines:
        if current and len(current) + len(line) + 1 > MAX_CHARS:
            texts.append(current)
            current = current[-OVERLAP_CHARS:].partition(" ")[2]
        current = f"{current}\n{line}" if current else line
    return [*texts, current] if current else texts


def chunk_document(page_texts: list[tuple[int, str]]) -> list[Chunk]:
    pages = [[s for line in text.split("\n") if (s := line.strip())] for _, text in page_texts]
    repeated = running_lines(pages)
    chunks: list[Chunk] = []
    heading = ""

    def save(page_no: int, lines: list[str]) -> None:
        for text in split_long(lines):
            if len(text) >= MIN_CHARS:
                index = len(chunks)
                chunks.append(
                    Chunk(page_no=page_no, chunk_index=index, heading=heading or None, text=text)
                )

    for (page_no, _), page_lines in zip(page_texts, pages, strict=True):
        section: list[str] = []
        in_heading = False  # True while reading the lines of a heading
        lines = drop_matrices([x for x in page_lines if x not in repeated])
        courses = course_headings(lines)
        for i, line in enumerate(lines):
            if i in courses or i - 1 in courses or is_heading(line):
                if in_heading and i not in courses:
                    if len(heading) + len(line) < MAX_HEADING:
                        heading = f"{heading} {line}"  # wrapped, or a code and its name
                else:
                    if len("\n".join(section)) >= MIN_CHARS:  # else keep it with what follows
                        save(page_no, section)
                        section = []
                    heading = line
                in_heading = True
            else:
                in_heading = False
            section.append(line)
        save(page_no, section)
    return chunks


def chunk_all() -> None:
    total = 0
    with Session() as session:
        has_chunks = select(Chunk.document_id).distinct()
        docs = session.scalars(select(Document).where(Document.id.not_in(has_chunks))).all()
        print(f"{len(docs)} documents to chunk")

        for doc in docs:
            pages = session.execute(
                select(Page.page_no, Page.text)
                .where(Page.document_id == doc.id, Page.text != "")
                .order_by(Page.page_no)
            )
            chunks = chunk_document([(page_no, text) for page_no, text in pages])
            for chunk in chunks:
                chunk.document_id = doc.id
            session.add_all(chunks)
            session.commit()
            total += len(chunks)

    print(f"saved {total} chunks")


if __name__ == "__main__":
    chunk_all()
