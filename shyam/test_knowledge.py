"""Compact regression tests. No model download or database required."""
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from shyam.ingestion import (DOCUMENTS_DIR, SourceMetadata, build_chunks,
                             extract_pages, ingest_file, load_source_register,
                             split_tokens)


class FakeTokenizer:
    def __call__(self, text, **kwargs):
        return {"offset_mapping": [m.span() for m in re.finditer(r"\S+", text)]}

    def num_special_tokens_to_add(self, pair=False):
        return 2


class FakeModel:
    tokenizer = FakeTokenizer()
    max_seq_length = 256

    def encode(self, texts, **kwargs):
        class Vectors(list):
            def tolist(self):
                return list(self)
        return Vectors([[1.0, 0.0] for _ in texts])


class FakeCollection:
    """In-memory stand-in: tests our orchestration, not real vector search."""
    def __init__(self):
        self.rows = {}

    def get(self, where, include):
        rows = {key: m for key, m in self.rows.items()
                if m["doc_id"] == where["doc_id"]}
        return {"ids": list(rows), "metadatas": list(rows.values())}

    def add(self, ids, documents, embeddings, metadatas):
        assert len(ids) == len(documents) == len(embeddings) == len(metadatas)
        assert not set(ids).intersection(self.rows)
        self.rows.update(zip(ids, metadatas))

    def delete(self, where):
        self.rows = {key: m for key, m in self.rows.items()
                     if m["doc_id"] != where["doc_id"]}


@pytest.fixture
def sources():
    return load_source_register()


def test_source_register(sources):
    assert len(sources) == 3
    assert sources["CIRC-2026-07"].supersedes == "RET-POL-2024#3.1"
    assert all(source.synthetic == "Y" for source in sources.values())


def test_invalid_metadata(sources):
    values = sources["RET-POL-2024"].model_dump()
    values["authority_level"] = 9
    with pytest.raises(ValidationError):
        SourceMetadata.model_validate(values)


def test_bad_header(tmp_path):
    path = tmp_path / "source_register.csv"
    path.write_text("\ndoc_id,title\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid CSV header"):
        load_source_register(path)


@pytest.mark.parametrize("doc_id,section,expected", [
    ("RET-POL-2024", "3.1", "10 calendar days"),
    ("CIRC-2026-07", "1.1", "7 calendar days"),
    ("FAQ-2026-09", "1.1", "15 calendar days"),
])
def test_clauses(doc_id, section, expected):
    chunks = build_chunks(DOCUMENTS_DIR / f"{doc_id}.txt", FakeTokenizer())
    assert any(c["section"] == section and expected in c["text"] for c in chunks)
    assert all(c["page"] is None for c in chunks)


def test_token_overlap():
    chunks = split_tokens("one two three four five six seven", FakeTokenizer(), size=4, overlap=1)
    assert chunks == ["one two three four", "four five six seven"]


def test_pdf_page_numbers(tmp_path):
    import pymupdf
    path = tmp_path / "sample.pdf"
    with pymupdf.open() as doc:
        for text in ("SECTION 1: RETURNS\n1.1 Window\nSeven days.", "1.2 Exceptions\nSee support."):
            page = doc.new_page()
            page.insert_text((72, 72), text)
        doc.save(path)
    chunks = build_chunks(path, FakeTokenizer())
    assert any(c["page"] == 1 and c["section"] == "1.1" for c in chunks)
    assert any(c["page"] == 2 and c["section"] == "1.2" for c in chunks)


def test_docx_table_order(tmp_path):
    from docx import Document
    path = tmp_path / "sample.docx"
    doc = Document()
    doc.add_paragraph("SECTION 4: REFUNDS")
    doc.add_paragraph("4.2 Restocking")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "GOLD"
    table.rows[0].cells[1].text = "5 percent"
    doc.add_paragraph("Subject to conditions.")
    doc.save(path)
    page, text = extract_pages(path)[0]
    assert page is None
    assert text.index("GOLD | 5 percent") < text.index("Subject to conditions")


def test_index_and_duplicate(sources):
    source = sources["RET-POL-2024"]
    collection, model = FakeCollection(), FakeModel()
    path = DOCUMENTS_DIR / f"{source.doc_id}.txt"
    first = ingest_file(path, source, collection=collection, model=model)
    second = ingest_file(path, source, collection=collection, model=model)
    assert first["status"] == "indexed" and first["chunks_indexed"] > 0
    assert second["status"] == "unchanged" and second["chunks_indexed"] == 0
    assert len(collection.rows) == first["chunks_indexed"]
    assert all(row["authority_level"] == 1 for row in collection.rows.values())


def test_reject_changed_document_id(sources, tmp_path):
    source = sources["RET-POL-2024"]
    collection, model = FakeCollection(), FakeModel()
    path = DOCUMENTS_DIR / f"{source.doc_id}.txt"
    ingest_file(path, source, collection=collection, model=model)
    changed = tmp_path / "changed.txt"
    changed.write_text("A different document", encoding="utf-8")
    with pytest.raises(ValueError, match="already exists"):
        ingest_file(changed, source, collection=collection, model=model)
