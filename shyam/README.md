# RetailAI — Shyam / Member 1

## Phase 1: searchable knowledge base

Run from the repository root with the existing `retailai` environment active:

```powershell
python -m pip install -r shyam/requirements.txt
python -m pip check
python -m pytest shyam/test_knowledge.py -v
python -m shyam.ingestion index
python -m shyam.ingestion status
python -m shyam.ingestion search "What is the electronics return window?" --top-k 8
```

First real indexing downloads the MiniLM model, unless it is already cached. Subsequent explicit indexing skips identical sources; the status command does not re-ingest. The model runs on CPU. Persistent Chroma files live at `shyam/storage/chroma/` by default (ignored by Git). The platform maintainer may set `RETAILAI_CHROMA_PATH` before process startup to use a mounted volume.

## Implementation

`ingestion.py` validates Annex B metadata, loads CSV, extracts TXT, text-based PDF and DOCX (including table rows), splits on numbered sections and then the actual embedding tokenizer, and stores explicit normalized MiniLM vectors with metadata. Chroma's default L2 distance on normalized embeddings gives the same ranking as cosine similarity. Chunk IDs are document ID plus ordinal; a SHA-256 fingerprint prevents accidental duplicate/revised-ID overwrites. The CSV file is an initial corpus manifest, not the eventual live metadata authority.

`search` is a diagnostic candidate retrieval command, NOT an authoritative answer. It may show obsolete, future, conflicting or untrusted sources. Phase 2 will implement applicability, precedence, citations, conflict and abstention handling. Phase 3 will connect the same resolver to the shared SQLite registry, add validated rule extraction, durable live source publication and the public `shyam.service` interface. Phase 4 will add evaluation and final integration.

## Team agreement

All three documents are fictional and marked synthetic. Thresholds retain the earlier proposed policy: electronics 10 days historically, 7 from 2026-08-01; fashion 30; home 15; beauty and grocery non-returnable. Changed-mind restocking: STANDARD 10%, GOLD 5%, PLATINUM 0%; reverse shipping: INR 60/30/0. Both waived for DEFECTIVE, DAMAGED and WRONG_ITEM. Net refund above INR 10000 needs human approval. Confirm these with Member 2 before finalizing their synthetic dataset or registry. Use the current files for clause numbers. Dates are scenario dates; `retrieved_on` marks the authored corpus date.

## Limitations

Text-based documents only; image-only or blank PDF pages are rejected pending OCR or review. PDF layout/table extraction is best-effort; DOCX table rows are preserved as text. Regex recognizes our numbered policy convention, not every external document layout. TXT and DOCX have no fabricated page numbers. Metadata structure validation is not issuer authentication. Initial indexing assumes small documents and one writer. Do not use this primitive directly as a public live-ingestion endpoint; that endpoint requires coordinated source/rule publication, input size and authorization controls. The tests use stand-ins for the embedding model and vector store; the real indexing and search commands are required smoke tests. Dependency ranges are provisional until verified together on the team's target machines.

## AI usage disclosure

ChatGPT assisted with architecture, corpus drafting, code, test design and documentation. Review and understand the code, run the supplied tests and real indexing/search locally, then record the actual results and any changes here before submission. This package is not a claim of final system compliance or completed evaluation. Follow the organisers' permitted build window.

## Phase 2: resolved policy evidence

Keep the existing Phase 1 database; no re-index is required for the unchanged corpus.

```powershell
python -m pytest shyam/test_knowledge.py -q
python -m shyam.retrieval "What is the electronics return window?" --as-of 2026-10-06
python -m shyam.retrieval "What is the electronics return window?" --as-of 2026-07-31
python -m shyam.retrieval "How do I claim warranty for a defective product?" --as-of 2026-10-06
python -m shyam.retrieval "What is the return window?"
```

`policy_engine.py`: `Claim` represents a comparable policy proposition with its source, scope, citation and value. `resolve_claims` filters scope and inclusive effective dates, applies clause-level explicit supersession for level 1/2, then authority, then effective-date recency. Contradictory tied values or cycles are flagged; level 5 cannot supply authoritative decisions. Future scoped claims are kept separately as upcoming information.

`retrieval.py`: `retrieve_evidence(question, *, as_of_date=None, category=None, tier=None)` returns a JSON-compatible evidence envelope. The corpus is small, so `ranked_chunks` requests all indexed chunks, preventing a narrow semantic top-k from hiding the authoritative clause. It excludes standalone headings and front matter. The deterministic topic adapter recognizes known policy question patterns, extracts explicit return-window values and maps the existing corpus's other procedural topics to known clauses. Unknown questions abstain and missing product categories prompt clarification. This is an evidence provider, not the final `/ask` response or a personal eligibility calculator. Use only `evidence` as authoritative content, not rejected alternatives or upcoming changes; preserve `citations`, `answer_type`, `resolution`, `conflicts_detected` for the agent and audit.

Phase 2 is intentionally scoped to the initial corpus and recognizable return-window statements; it does not establish arbitrary unseen clause semantics, authenticated provenance, robust multi-topic planning or live publication. Phase 3 must validate new structured claims and connect the SQLite registry to the same precedence resolver, rather than treating regex extraction as universal. The CLI's default as-of date is the local date; the API should pass the validated request date explicitly. No new dependencies are required. The all-chunk approach is appropriate for the 47-chunk demo, not a large production corpus.

AI-assisted Phase 2: retrieval adapter, deterministic precedence, regression tests and documentation. Isolated tests passed 24/24 with test substitutes and real corpus text; the actual Phase 2 Chroma query must still be verified locally. Record local results here before submission.
