"""Index every chunk in Qdrant so it can be found by hybrid search.

Each chunk gets two vectors:
- "dense": a bge-small embedding, which finds text with a similar meaning;
- "bm25": a keyword vector, which finds exact words such as "22CSC05" or "hostel".
The search step queries both and merges the two result lists.

The text that is embedded starts with the document title and the chunk's heading, so a
chunk can be found by them too. The chunk text, title, page and link are stored with each
point, so search results can be shown and cited without asking PostgreSQL.

Chunks already in Qdrant are skipped, and points whose chunk no longer exists are deleted,
so this is safe to re-run. The two models (about 70 MB) are downloaded on the first run.

    uv run python -m unidesk.index
"""

from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models
from sqlalchemy import select

from unidesk.config import settings
from unidesk.db import Chunk, Document, Session

COLLECTION = "chunks"
SPARSE_MODEL = "Qdrant/bm25"
DENSE_SIZE = 384  # length of a bge-small vector
BATCH = 256  # chunks sent to Qdrant at a time
EMBED_BATCH = 32  # small batches embed faster, because each is padded to its longest text


def embedding_text(title: str, heading: str | None, text: str) -> str:
    return "\n".join(part for part in (title, heading, text) if part)


def create_collection(client: QdrantClient) -> None:
    if client.collection_exists(COLLECTION):
        return
    client.create_collection(
        COLLECTION,
        vectors_config={
            "dense": models.VectorParams(size=DENSE_SIZE, distance=models.Distance.COSINE)
        },
        # IDF makes rare words count for more, as in classic BM25.
        sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    # Fields that search results can be filtered on.
    client.create_payload_index(COLLECTION, "category", models.PayloadSchemaType.KEYWORD)
    client.create_payload_index(COLLECTION, "is_latest", models.PayloadSchemaType.BOOL)


def indexed_ids(client: QdrantClient) -> set[int]:
    ids: set[int] = set()
    offset = None
    while True:
        points, offset = client.scroll(COLLECTION, limit=10_000, offset=offset)
        ids.update(int(point.id) for point in points)
        if offset is None:
            return ids


def to_point(chunk: Chunk, doc: Document, dense, sparse) -> models.PointStruct:
    return models.PointStruct(
        id=chunk.id,
        vector={
            "dense": dense.tolist(),
            "bm25": models.SparseVector(
                indices=sparse.indices.tolist(), values=sparse.values.tolist()
            ),
        },
        payload={
            "document_id": doc.id,
            "title": doc.title,
            "category": doc.category,
            "source_url": doc.source_url,
            "is_latest": doc.is_latest,
            "page_no": chunk.page_no,
            "heading": chunk.heading,
            "text": chunk.text,
        },
    )


def index_all() -> None:
    client = QdrantClient(settings.qdrant_url)
    create_collection(client)
    cache = str(settings.models_dir)
    dense_model = TextEmbedding(settings.embedding_model, cache_dir=cache)
    sparse_model = SparseTextEmbedding(SPARSE_MODEL, cache_dir=cache)

    with Session() as session:
        rows = session.execute(select(Chunk, Document).join(Document).order_by(Chunk.id)).all()

    in_qdrant = indexed_ids(client)
    removed = in_qdrant - {chunk.id for chunk, _ in rows}
    if removed:
        client.delete(COLLECTION, models.PointIdsList(points=list(removed)))
    todo = [(chunk, doc) for chunk, doc in rows if chunk.id not in in_qdrant]
    print(f"{len(todo)} chunks to index, {len(removed)} old points removed")

    for start in range(0, len(todo), BATCH):
        batch = todo[start : start + BATCH]
        texts = [embedding_text(doc.title, chunk.heading, chunk.text) for chunk, doc in batch]
        vectors = zip(
            dense_model.embed(texts, batch_size=EMBED_BATCH), sparse_model.embed(texts), strict=True
        )
        points = [
            to_point(chunk, doc, dense, sparse)
            for (chunk, doc), (dense, sparse) in zip(batch, vectors, strict=True)
        ]
        client.upsert(COLLECTION, points)
        done = start + len(batch)
        if done % (BATCH * 20) == 0 or done == len(todo):
            print(f"{done}/{len(todo)} done")

    print(f"Qdrant now holds {client.count(COLLECTION).count} chunks")


if __name__ == "__main__":
    index_all()
