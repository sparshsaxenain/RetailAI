"""Phase 1: validate, extract, chunk, embed and persist retail documents."""
import argparse
import csv
import hashlib
import json
import os
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal, Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic import field_validator, model_validator

MODULE_DIR = Path(__file__).resolve().parent
DOCUMENTS_DIR = MODULE_DIR / "documents"
REGISTER_PATH = DOCUMENTS_DIR / "source_register.csv"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
COLLECTION_NAME = "retail_policy_minilm_v1"
SUPPORTED = {".txt", ".pdf", ".docx"}

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SourceMetadata(BaseModel):
    """All 14 fields required by Annex B of the participant guide."""
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    doc_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
    title: NonEmpty
    issuer: NonEmpty
    authority_level: int = Field(ge=1, le=5)
    doc_type: Literal["regulation", "circular", "notice", "faq", "handbook", "unofficial"]
    version: NonEmpty
    effective_from: date
    effective_to: date | None = None
    supersedes: str = ""
    scope_categories: NonEmpty
    scope_tiers: NonEmpty
    provenance: NonEmpty
    retrieved_on: date
    synthetic: Literal["Y", "N"]

    @field_validator("effective_to", mode="before")
    @classmethod
    def blank_date(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("scope_categories", "scope_tiers")
    @classmethod
    def normalize_scope(cls, value):
        parts = list(dict.fromkeys(p.strip().upper() for p in value.split(";")))
        if "" in parts or ("ALL" in parts and len(parts) > 1):
            raise ValueError("Invalid scope; use ALL or a semicolon-separated list")
        return ";".join(parts)

    @model_validator(mode="after")
    def valid_dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to precedes effective_from")
        return self


def load_source_register(path=REGISTER_PATH):
    """Read the initial manifest; fail clearly on invalid rows or duplicate IDs."""
    sources = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        headers = reader.fieldnames or []
        expected = set(SourceMetadata.model_fields)
        if set(headers) != expected or len(headers) != len(expected):
            raise ValueError(f"Invalid CSV header: expected {sorted(expected)}, got {headers}")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"Malformed CSV row {reader.line_num}")
            source = SourceMetadata.model_validate(row)
            if source.doc_id in sources:
                raise ValueError(f"Duplicate document ID: {source.doc_id}")
            sources[source.doc_id] = source
    if not sources:
        raise ValueError("Source Register is empty")
    return sources


def extract_pages(path):
    """Return (page_number, text) pairs; None means no reliable physical page."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".txt":
        pages = [(None, path.read_text(encoding="utf-8-sig"))]
    elif suffix == ".pdf":
        import pymupdf
        with pymupdf.open(path) as doc:
            pages = [(i, page.get_text("text", sort=True))
                     for i, page in enumerate(doc, start=1)]
        if any(not text.strip() for _, text in pages):
            raise ValueError("PDF has a blank/image-only page; inspect it or OCR it before ingestion")
    elif suffix == ".docx":
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        lines = []
        for block in Document(path).iter_inner_content():
            if isinstance(block, Paragraph):
                lines.append(block.text)
            elif isinstance(block, Table):
                # Preserve table rows and cell boundaries in reading order.
                lines.extend(" | ".join(cell.text.replace("\n", " ") for cell in row.cells)
                             for row in block.rows)
        pages = [(None, "\n".join(lines))]
    else:
        raise ValueError(f"Unsupported file format: {suffix}")
    if not any(text.strip() for _, text in pages):
        raise ValueError("No extractable document text")
    return pages


SECTION = re.compile(r"^SECTION\s+(\d+)\s*:\s*(.+)$", re.I)
CLAUSE = re.compile(r"^(\d+(?:\.\d+)+)(?:\s+.*)?$")


def section_blocks(pages):
    """Keep numbered clauses separate and do not join text across PDF pages.

    Unnumbered text is retained, with page/line location rather than invented
    section numbers. The regex is intended for our numbered policy convention.
    """
    blocks = []
    section, heading = "", ""
    for page, text in pages:
        buffer = []
        start = 1

        def flush(end):
            content = "\n".join(buffer).strip()
            if content:
                blocks.append({"text": content, "section": section,
                               "section_heading": heading, "page": page,
                               "line_start": start, "line_end": end})

        lines = text.splitlines()
        for number, raw in enumerate(lines, 1):
            line = raw.strip()
            major = SECTION.fullmatch(line)
            clause = CLAUSE.fullmatch(line)
            if major or clause:
                flush(number - 1)
                buffer = []
                start = number
                if major:
                    section, heading = major.group(1), major.group(2)
                else:
                    section = clause.group(1)
            buffer.append(raw)
        flush(len(lines))
    return blocks


def split_tokens(text, tokenizer, size=200, overlap=30):
    """Split long blocks using original character offsets, not decoded text."""
    if not 0 <= overlap < size:
        raise ValueError("Require 0 <= overlap < size")
    offsets = tokenizer(text, add_special_tokens=False, truncation=False,
                        return_offsets_mapping=True)["offset_mapping"]
    if not offsets:
        return [text] if text.strip() else []
    if len(offsets) <= size:
        return [text]
    chunks = []
    for start in range(0, len(offsets), size - overlap):
        stop = min(start + size, len(offsets))
        left = 0 if start == 0 else offsets[start][0]
        right = len(text) if stop == len(offsets) else offsets[stop - 1][1]
        chunks.append(text[left:right].strip())
        if stop == len(offsets):
            break
    return chunks


def build_chunks(path, tokenizer, size=200, overlap=30):
    """Produce text chunks with source locations, retaining clause boundaries."""
    chunks = []
    for block in section_blocks(extract_pages(path)):
        for text in split_tokens(block["text"], tokenizer, size, overlap):
            chunks.append({**block, "text": text})
    if not chunks:
        raise ValueError("Document produced no chunks")
    return chunks


@lru_cache(maxsize=1)
def get_model():
    # Lazy loading: importing this file does not download a model.
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME, device="cpu")


@lru_cache(maxsize=1)
def get_collection():
    import chromadb
    path = Path(os.environ.get("RETAILAI_CHROMA_PATH", MODULE_DIR / "storage" / "chroma"))
    path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(path))
    # Explicit vectors avoid Chroma's default embedding model. Normalized
    # vectors with default L2 ranking give the same ordering as cosine.
    return client.get_or_create_collection(COLLECTION_NAME, embedding_function=None)


def embed(texts, model):
    return model.encode(texts, normalize_embeddings=True,
                        show_progress_bar=False).tolist()


def ingest_file(path, metadata, *, collection=None, model=None):
    """Index one unique source; identical re-ingestion is a no-op.

    This is a local single-writer indexing primitive, not the final public
    live-ingestion transaction (which must also publish SQLite rules).
    """
    path = Path(path)
    source = SourceMetadata.model_validate(metadata)
    if path.suffix.lower() not in SUPPORTED:
        raise ValueError(f"Unsupported format: {path.suffix}")
    digest = hashlib.sha256(path.read_bytes() + b"\0" +
                            source.model_dump_json().encode()).hexdigest()
    collection = collection if collection is not None else get_collection()
    existing = collection.get(where={"doc_id": source.doc_id}, include=["metadatas"])
    if existing["ids"]:
        rows = existing["metadatas"]
        if all(r.get("content_hash") == digest and
               r.get("chunk_count") == len(existing["ids"]) for r in rows):
            return {"doc_id": source.doc_id, "chunks_indexed": 0, "status": "unchanged"}
        raise ValueError(f"Document ID {source.doc_id} already exists or is incomplete; use a new ID for a new version")

    model = model if model is not None else get_model()
    size = min(200, model.max_seq_length - model.tokenizer.num_special_tokens_to_add(pair=False))
    chunks = build_chunks(path, model.tokenizer, size=size, overlap=min(30, size - 1))
    texts = [chunk["text"] for chunk in chunks]
    vectors = embed(texts, model)
    base = {k: ("" if v is None else v) for k, v in source.model_dump(mode="json").items()}
    ids, metadatas = [], []
    for i, chunk in enumerate(chunks):
        ids.append(f"{source.doc_id}:{i:05d}")
        metadatas.append({**base, "section": chunk["section"],
                          "section_heading": chunk["section_heading"],
                          "page": chunk["page"] or 0,
                          "line_start": chunk["line_start"], "line_end": chunk["line_end"],
                          "filename": path.name, "content_hash": digest,
                          "chunk_count": len(chunks)})
    # Seed the persistent vector store. Large production uploads need batching
    # and staged publication; this milestone assumes small policy documents.
    try:
        collection.add(ids=ids, documents=texts, embeddings=vectors, metadatas=metadatas)
    except Exception:
        collection.delete(where={"doc_id": source.doc_id})
        raise
    return {"doc_id": source.doc_id, "chunks_indexed": len(chunks), "status": "indexed"}


def bootstrap():
    """Explicitly seed the three manifest documents; never run on every import."""
    sources = load_source_register()
    paths = []
    for doc_id, source in sources.items():
        files = [p for p in DOCUMENTS_DIR.iterdir()
                 if p.stem == doc_id and p.suffix.lower() in SUPPORTED]
        if len(files) != 1:
            raise ValueError(f"Expected one source file for {doc_id}; found {len(files)}")
        paths.append((files[0], source))
    for path, source in paths:
        print(json.dumps(ingest_file(path, source)))
    print(f"Total stored chunks: {get_collection().count()}")


def preview_search(question, top_k=5):
    """Debug-only raw semantic candidates, NOT authoritative policy answers."""
    question = question.strip()
    if not question or top_k < 1:
        raise ValueError("Question must not be empty and top_k must be positive")
    collection = get_collection()
    count = collection.count()
    if count == 0:
        return []
    result = collection.query(query_embeddings=embed([question], get_model()),
                              n_results=min(top_k, count),
                              include=["documents", "metadatas", "distances"])
    candidates = []
    for text, meta, distance in zip(result["documents"][0], result["metadatas"][0],
                                    result["distances"][0]):
        candidates.append({"text": text, "distance": distance,
                           "citation": {"doc_id": meta["doc_id"], "title": meta["title"],
                                        "section": meta["section"] or None,
                                        "page": meta["page"] or None,
                                        "version": meta["version"],
                                        "effective_from": meta["effective_from"]},
                           "authority_level": meta["authority_level"]})
    return candidates


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="Index the initial document corpus")
    sub.add_parser("status", help="Count stored chunks without re-ingesting")
    query = sub.add_parser("search", help="Show raw candidate evidence")
    query.add_argument("question")
    query.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    if args.command == "index":
        bootstrap()
    elif args.command == "status":
        print(f"Total stored chunks: {get_collection().count()}")
    else:
        print("RAW CANDIDATES ONLY — not resolved policy evidence")
        print(json.dumps(preview_search(args.question, args.top_k), indent=2, ensure_ascii=False))
