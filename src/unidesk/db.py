"""Database tables and connection.

Tables are created with `create_all()`; there are no migrations in this project.
If you change a table, reset the database:

    docker compose down -v && docker compose up -d
    uv run python -m unidesk.db
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from unidesk.config import settings

engine = create_engine(settings.database_url)
Session = sessionmaker(engine)


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    # Store every datetime with its time zone.
    type_annotation_map = {datetime: DateTime(timezone=True)}  # noqa: RUF012


class Document(Base):
    """One collected file (PDF, Word or saved web page) from the CBIT website."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_url: Mapped[str] = mapped_column(String(1000), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(50))  # fees, transport, curriculum, ...
    doc_type: Mapped[str] = mapped_column(String(10))  # pdf, html, docx
    file_path: Mapped[str] = mapped_column(String(500))  # relative to DATA_DIR
    content_hash: Mapped[str] = mapped_column(String(64))  # sha256, to skip unchanged files
    collected_at: Mapped[datetime]
    is_latest: Mapped[bool] = mapped_column(default=True)  # False for older versions

    pages: Mapped[list["Page"]] = relationship(back_populates="document")


class Page(Base):
    """The text of one page (a web page counts as a single page)."""

    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    page_no: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    ocr: Mapped[bool] = mapped_column(default=False)  # True if the text came from Tesseract

    document: Mapped[Document] = relationship(back_populates="pages")


class Chunk(Base):
    """A piece of a page, sized for embedding and search."""

    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    page_no: Mapped[int]
    chunk_index: Mapped[int]
    heading: Mapped[str | None] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(Text)


class Fee(Base):
    """A fee amount taken from an official fee document."""

    __tablename__ = "fees"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    academic_year: Mapped[str] = mapped_column(String(10))  # e.g. 2026-27
    fee_type: Mapped[str] = mapped_column(String(50))  # tuition, hostel, bus, exam, ...
    program: Mapped[str | None] = mapped_column(String(100))  # e.g. B.E., M.Tech, MBA
    year_of_study: Mapped[int | None]
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # in rupees
    period: Mapped[str] = mapped_column(String(20))  # per_year, per_semester, one_time
    notes: Mapped[str | None] = mapped_column(Text)
    page_no: Mapped[int | None]


class TransportRoute(Base):
    """A college bus route with its stops."""

    __tablename__ = "transport_routes"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    route_no: Mapped[str] = mapped_column(String(20))
    route_name: Mapped[str] = mapped_column(String(200))
    stops: Mapped[str] = mapped_column(Text)  # stops in order, comma-separated
    academic_year: Mapped[str | None] = mapped_column(String(10))


class Ticket(Base):
    """A demo support ticket. Stored only in this database; never sent to CBIT."""

    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    question: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="open")


def create_tables() -> None:
    Base.metadata.create_all(engine)


if __name__ == "__main__":
    create_tables()
    print("Tables ready:", ", ".join(Base.metadata.tables))
