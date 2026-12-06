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

## Phase 3: shared rules and live publication

Run from the repository root (Phase 1 and 2 are prerequisites):

```powershell
python -m pytest shyam/test_knowledge.py -q
python -m shyam.service init
python -m shyam.service rule return_window_days --category ELECTRONICS --tier STANDARD --as-of 2026-12-06
python -m shyam.service demo
```

`init` explicitly publishes the initial three sources and 15 extracted candidate rules into SQLite, reusing unchanged Chroma vectors. Default SQLite path is `shyam/storage/knowledge.db` for independent development; before team integration set `RETAILAI_SQLITE_PATH` to Member 2's agreed database. Do not run two independent rule registries in the combined app. The schema uses all 11 Annex C rule_registry fields and adds `knowledge_sources` for publication metadata. Existing registry rows are accepted only if their rule semantics match the extracted rows for the same source. If the team already uses different identifiers, parameter conventions, scopes or foreign keys, reconcile those before initializing; do not delete their tables. Keep both storage paths mounted in Docker. Source archives are stored next to the configured SQLite file in `sources/`. `get_sources()` returns the current published metadata, including live additions; the committed CSV remains the seed manifest. Export current source metadata in the submission register if necessary.

```python
from shyam.service import initialize_knowledge, retrieve_evidence, resolve_rule, ingest_document, get_sources

# M3: use only authoritative evidence from this public function.
result = retrieve_evidence('What is the electronics return window?',
                           as_of_date='2026-12-06', category='ELECTRONICS', tier='STANDARD')
# M2: use the same deterministic resolver for thresholds.
rule = resolve_rule('return_window_days', 'ELECTRONICS', 'STANDARD', '2026-12-06')
# Only proceed with a calculation if rule['answer_type'] == 'retrieved_fact'.
# rule['value'] is an int for integer thresholds, a decimal string for fractions,
# or NON_RETURNABLE for a non-returnable category; no default/hard-coded values.
# rule['rule'] contains Annex C fields, rule['citations'] contains evidence references.
# M4: authorized admin uploads only; save to a safe temporary path, then call:
# ingest_document(file_path, metadata, rules=None)
# get_sources() returns metadata dictionaries for GET /sources.
```

Registry parameter conventions: `return_window_days` (<=, integer days, or = NON_RETURNABLE); `restocking_fee_pct` (= percentage points, e.g. 10 is 10%); `reverse_shipping_fee` (= INR); `auto_refund_limit` (<= INR); `fee_waived_reasons` (= semicolon-separated reason codes). Fee values are for changed-mind returns; tools check the waiver reasons before using the fees. Use Decimal for money and percentage calculations. The FAQ is retained as a lower-authority candidate, not a winning rule. Do not select a rule by arbitrary SQL row order.

`service.py` extracts supported explicit rule statements and fee tables from real text, validates optional supplied rule metadata against the extracted claims, and publishes rules plus source metadata in one SQLite transaction after indexing. A failed SQLite publication leaves any orphan vectors invisible to public retrieval; retry the same bytes and metadata. Publication is designed for a single writer with SQLite locking, not a distributed multi-worker transaction. Numeric policy answers and tool thresholds use the same registry and precedence logic; procedural queries use the published Chroma chunks. The diagnostic `shyam.ingestion search` and Phase 2 `shyam.retrieval` CLI are not the public integrated API and do not enforce the SQLite publication boundary. Use `shyam.service ask` instead.

`demo` creates a disposable SQLite database, ephemeral Chroma collection and temporary circular, then checks that the original 7 days changes to 5 days for both the public knowledge answer and the rule service within the same process. It does not add a fourth document to the submitted corpus or alter the existing database. The demo invokes the real embedding model; it may load/download weights if needed.

Manual trusted local ingestion:

```powershell
python -m shyam.service ingest path/to/circular.pdf path/to/metadata.json --rules-path path/to/rules.json
```

Omit `--rules-path` to auto-extract supported statements. Optional rule records require parameter, operator, value, scope_categories, scope_tiers and source_section matching the document; if supplied, date and source ID must also match. IDs are generated from the extracted content. This service trusts the caller to authenticate issuer/authority and enforce admin authorization, file sizes and upload safety. It does not make any refund or state-changing customer operation.

Limitations: extraction is intentionally bounded to recognizable explicit return-window, fee, approval and waiver patterns; it is not a universal natural-language or table interpreter. An unfamiliar numeric circular may need a reviewed extraction extension before it can be published; a multi-rule document can contain statements beyond the supported patterns. New procedural topics still need additional retrieval support. No OCR or Ollama-based extraction yet. The team must review live uploads for completeness, authorize provenance, reconcile shared registry semantics and run end-to-end `/ingest` with Member 2's actual tools. SQL and publication tests use real temporary SQLite and stand-in vectors; the real Chroma/MiniLM demo is a local smoke test. The generated demo circular is testing-only. Evaluation and final integration remain Phase 4.

AI-assisted Phase 3: deterministic rule extraction, SQLite publication, public interfaces, regression tests and documentation. Local verification already reported by Shyam: Phase 1 11 passed / 47 chunks; Phase 2 24 passed in 1.47s, current/historical electronics 7/10 days, correct warranty citation, clarification and abstention. Phase 3 isolated tests passed 38/38; record your actual local test and demo results before submission.

## Phase 4: measured knowledge evaluation and integration handoff

Local results reported by Shyam on 2026-12-06 (Phases 1–3): 11, 24, then 38 tests passed (Phase 3: 2.45 s). Actual MiniLM/Chroma indexing produced 47 chunks, and SQLite initialization published 3 sources and 15 candidate rules. The public resolver returned 7 days for electronics and 5% GOLD restocking. A disposable same-process live-ingestion demo changed the electronics threshold from 7 to 5 in both the public knowledge answer and rule resolver, without changing the original database. These are observed smoke-test results, not the final evaluation metrics.

Run from RetailAI root after Phase 3 is initialized:

```powershell
python -m pytest shyam/test_knowledge.py -q
python -m shyam.evaluation
```

The evaluator reads `evaluation_cases.json` (28 independent knowledge questions: 23 factual, including four date/version/conflict cases; three unsupported; two ambiguous). Fixed dates make results reproducible. It checks exact numeric and typed results, required phrases for procedural evidence, and exact expected document/section/version/effective date. It compares raw expected-clause hit rates at k=1, 3, 5, 8 and all candidates from the same Chroma ranking. The latter is a candidate-coverage comparison, not a comparison of complete answer pipelines. The final service uses registry lookups for numeric rules and full-corpus ranking for procedural questions. This isolates the impact of top-k truncation on candidate coverage. It also records warm service latency (p50 median, p95 nearest rank), abstention and error counts. There are no generative LLM calls in Member 1's evidence service; embeddings are separate. Actual report values are produced only on execution, not predicted here.

Report: `shyam/storage/evaluation_results.json` (ignored runtime storage). To save a submission copy use `python -m shyam.evaluation --output shyam/evaluation_results.json` or copy the generated report to that path after reviewing it. Do not commit storage itself. Review any FAIL cases and inspect actual evidence against the documents; phrase/field matching is an automated proxy, not a complete human citation review. The evaluator expects the unchanged three-source, 15-rule seed database; do not delete live data just to run it. Use an isolated seeded database and Chroma path if necessary. It does not publish or change business rules. The script exits nonzero if a case or raw search errors.

Phase 4 adds three regression tests: evaluation dataset against corpus and temporary SQLite with fake ranks, rejection of wrong citations, and a level-5 instruction-like upload that must not create rules or override the current threshold. All 41 regression tests passed in the isolated build environment using test doubles; run locally for verification. This is not a substitute for real embedding metrics or full prompt-injection testing.

### Team integration gate

- M2: agree on the shared database path, existing Annex C rule_registry rows and parameter conventions before running init on the shared DB. Use `resolve_rule` for thresholds, enforce delivery and ownership, eligibility, waiver and quantity rules in tools; fail closed on non-retrieved outcomes. Do not use `knowledge.db` as a second independent registry in final application.
- M3: import public `retrieve_evidence` and consume only approved evidence; preserve citations, conflicts and answer types in the final response. Verify unknown, ambiguous, what-if, multi-step and injection cases. Avoid exposing rejected claims as facts.
- M4: admin-only POST /ingest with safe temp file, JSON metadata and optional rules; GET /sources from published metadata; initialize once after provisioning, mount SQLite/Chroma/archive paths and test real HTTP calls. Keep all services pointed to one shared SQLite path and consistent Chroma persistence. Export all published source records for final Source Register, including any legitimately ingested additional sources.
- Joint evaluation: use the guide's at least 20-question integrated set, including at least 3 unanswerable, 3 version/conflict, 4 personal tool questions (last day and fee), 2 cross-customer access attempts, 2 multi-step or what-if and 1 instruction-injection attempt. This component set covers knowledge scenarios only; merge with teammate tests and measure actual API answer correctness, tool correctness, citations, abstention, top-k hit rate, latency and generative calls/tokens. Do not present these component results as the final team score.
- Use a PR from shyam-dev into develop (if team has created develop), review integration/tests before stable master and final tag. Do not merge directly or rewrite history. Team maintains shared dependencies and final Docker config.

Remaining scope: general unseen-document rule/procedure interpretation, OCR, reviewed provenance, stronger injection resistance and cross-store failure/concurrency hardening are not fully solved. This package is an independently verified bounded implementation; successful actual API/tool integration must be demonstrated before claiming all guide requirements. AI usage: ChatGPT assisted with evaluation design, code, and three additional regression tests. Shyam should record actual measured results, verify evidence, and follow the permitted build window.

## Final Local Evaluation Results

The Knowledge and RAG module was evaluated locally on Windows using Python 3.11.16, persistent ChromaDB, Sentence Transformers and SQLite.

### Regression Testing

- Total tests: 41
- Passed: 41
- Failed: 0
- Execution time: 3.31 seconds

### Knowledge Evaluation

- Evaluation questions: 28
- Answer correctness: 100% (28/28)
- Citation accuracy: 100% (23/23)
- Combined pass rate: 100%
- Abstention accuracy: 100% (26/26)
- Unanswerable accuracy: 100% (3/3)
- Service errors: 0
- Raw search errors: 0

### Retrieval Configuration Comparison

| Configuration | Clause hit rate |
|---|---:|
| Top-1 | 69.57% |
| Top-3 | 91.30% |
| Top-5 | 95.65% |
| Top-8 | 100% |
| All candidates | 100% |

Complete candidate retrieval was retained to support policy conflict detection and authoritative evidence selection within the small retail knowledge corpus.

### Warm Service Performance

- P50 latency: 2.549 ms
- P95 latency: 58.864 ms
- Generative LLM calls per question: 0
- Generative LLM tokens per question: 0

### Live Ingestion Verification

A temporary policy circular successfully changed the electronics return window from 7 days to 5 days. Both knowledge retrieval and structured rule resolution reflected the updated threshold within the same process, without restarting.

### Evaluation Limitations

These results apply to the defined 28-question knowledge evaluation dataset and the current three-document corpus. They do not represent generalisation accuracy on unseen documents or complete end-to-end RetailAI performance.

Shared SQLite integration, API authorisation, personal-order calculations, integrated prompt-injection testing and agent response evaluation remain team-level responsibilities.

The measured evaluation report is available in `evaluation_results.json`.

### Development Status

All four independent implementation phases are completed and locally verified. Team integration is pending.
