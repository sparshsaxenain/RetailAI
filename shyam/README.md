# RetailAI — Knowledge and RAG Engine

## Module Owner

Shyam — Member 1

## Objective

Develop a reliable, context-aware knowledge retrieval engine for an AI-powered retail customer support agent.

The module retrieves authorised retail policy information, resolves policy conflicts, provides verifiable citations and supports dynamic rule updates through live document ingestion.

## Responsibilities

- Retail policy document engineering
- Document metadata validation
- Source Register management
- PDF and DOCX document parsing
- Section-aware text chunking
- Semantic embedding generation
- Persistent ChromaDB storage
- Knowledge retrieval
- Source-backed citations
- Policy precedence and conflict resolution
- Dynamic rule extraction
- Live document ingestion
- Retrieval evaluation and testing

## Technology Stack

- Python 3.11
- Pydantic v2
- PyMuPDF
- python-docx
- Sentence Transformers
- all-MiniLM-L6-v2
- ChromaDB
- Ollama
- Pytest

## Git Workflow

- Development branch: `shyam-dev`
- Integration branch: `develop`
- Final branch: `master`

All module-specific implementation files are maintained inside `shyam/`.

## Environment Setup

Run the following commands from the RetailAI repository root:

    conda create -n retailai python=3.11 -y
    conda activate retailai
    python -m pip install -r shyam/requirements.txt

## Testing

    python -m pytest shyam/tests -v

## Integration

The knowledge module will expose public interfaces through `shyam/src/service.py`.

Other team members will consume these interfaces without modifying the internal implementation.

## Development Status

Phase 0 — Project foundation and dependency verification completed.

Remaining technologies and functionality will be implemented and tested in subsequent phases.