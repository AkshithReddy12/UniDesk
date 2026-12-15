"""Load the collected CBIT documents into the `documents` table.

Reads data/cbit/corpus.csv (one row per unique document) and records each file with
its source URL, category and SHA-256 hash. Running it again only changes files whose
content changed, so it is safe to re-run.

    uv run python -m unidesk.load
"""

import csv
import hashlib
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select

from unidesk.config import settings
from unidesk.db import Chunk, Document, Page, Session, create_tables

DOC_TYPES = {".pdf": "pdf", ".html": "html", ".htm": "html", ".docx": "docx", ".doc": "docx"}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve(local_path: str) -> Path:
    """corpus.csv paths are Windows-style and relative to DATA_DIR (e.g. raw\\docs\\x.pdf)."""
    path = Path(local_path.replace("\\", "/"))
    return path if path.is_absolute() else settings.data_dir / path


def collected_dates() -> dict[str, datetime]:
    """Download time per source URL, taken from manifest.csv."""
    manifest = settings.data_dir / "manifest.csv"
    dates: dict[str, datetime] = {}
    if manifest.exists():
        with manifest.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("collected_at"):
                    dates[row["source_url"]] = datetime.fromisoformat(row["collected_at"])
    return dates


def load_documents() -> None:
    create_tables()
    dates = collected_dates()
    counts = {"new": 0, "changed": 0, "unchanged": 0, "missing": 0}

    with (settings.data_dir / "corpus.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    with Session() as session:
        for row in rows:
            path = resolve(row["local_path"])
            if not path.exists():
                print("missing file:", path)
                counts["missing"] += 1
                continue

            content_hash = sha256_of(path)
            url = row["source_url"]
            doc = session.scalar(select(Document).where(Document.source_url == url))

            if doc is not None and doc.content_hash == content_hash:
                counts["unchanged"] += 1
                continue

            if doc is None:
                doc = Document(source_url=url)
                session.add(doc)
                counts["new"] += 1
            else:
                # The file changed: drop its old text so the next steps redo it.
                session.execute(delete(Chunk).where(Chunk.document_id == doc.id))
                session.execute(delete(Page).where(Page.document_id == doc.id))
                counts["changed"] += 1

            doc.title = row["title"] or path.stem
            doc.category = row["category"] or "other"
            doc.doc_type = DOC_TYPES.get(path.suffix.lower(), "other")
            doc.file_path = path.as_posix().removeprefix(settings.data_dir.as_posix() + "/")
            doc.content_hash = content_hash
            doc.collected_at = dates.get(url) or datetime.fromtimestamp(path.stat().st_mtime, UTC)
            doc.is_latest = "possible_older_version" not in (row.get("notes") or "")

        session.commit()

    print(
        f"{len(rows)} rows: {counts['new']} new, {counts['changed']} changed, "
        f"{counts['unchanged']} unchanged, {counts['missing']} missing files"
    )


if __name__ == "__main__":
    load_documents()
