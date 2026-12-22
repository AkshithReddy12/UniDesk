# UniDesk

An AI support desk for students of CBIT, Hyderabad. It answers questions about fees,
transport, curriculum, exams and campus life from the college's **public** website
documents, and cites the source of every answer.

This is a personal learning project. It is not affiliated with CBIT, and it has no access
to any private college system (ERP, results, payments).

## Stack

- **Python 3.12** with [uv](https://docs.astral.sh/uv/)
- **PostgreSQL**: documents, chunks and exact facts such as fees and bus routes
- **Qdrant**: hybrid search (bge-small embeddings + BM25, merged with RRF)
- **Gemini**: answers and fact extraction
- **MCP** (official Python SDK): exposes the search and lookup tools
- **LangGraph**: the agent that picks and calls tools
- **FastAPI** + **React**: chat API and web UI

## Getting started

```bash
docker compose up -d      # PostgreSQL on port 5433, Qdrant on 6333
cp .env.example .env      # then add your Gemini API key
uv sync
uv run python -m unidesk.db   # create the tables
```

The CBIT documents go in `data/cbit/` (not committed). Load them with:

```bash
uv run python -m unidesk.load      # record each file
uv run python -m unidesk.extract   # pull out the text, page by page
uv run python -m unidesk.ocr       # read scanned pages (about 10 minutes)
uv run python -m unidesk.chunk     # split the text into searchable pieces
uv run python -m unidesk.index     # add the pieces to Qdrant (1 to 2 hours on a laptop)
```

The OCR step needs [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html)
installed and on your PATH.

The index step downloads two small embedding models (65 MB) into `data/models` the first
time, and can be stopped and re-run: it skips chunks that are already in Qdrant. If the
download stalls, set `HF_HUB_DISABLE_XET=1` and run it again.

## Build plan

1. Project setup
2. Database tables
3. Load documents
4. Extract text
5. OCR for scanned pages
6. Chunk text
7. Index in Qdrant
8. Hybrid search
9. Extract fees and bus routes with Gemini
10. MCP server
11. Agent
12. Chat API
13. React UI
14. Polish
