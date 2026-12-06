"""Measure knowledge-level answers and raw semantic retrieval on the seed corpus.

Run with real persisted Chroma and MiniLM. No source or registry edits are made.
The CLI report is a component evaluation, not the full team API evaluation.
"""
import argparse
import json
import math
import statistics
import time
from pathlib import Path

from shyam import service, retrieval
from shyam.ingestion import MODULE_DIR, get_collection, get_model

CASES_PATH = MODULE_DIR / 'evaluation_cases.json'
TOP_K = (1, 3, 5, 8)
SOURCE_FIELDS = ('doc_id', 'section', 'version', 'effective_from')


def normalize(text):
    return ' '.join(text.casefold().split())


def source_key(source):
    return tuple(str(source.get(k)) for k in SOURCE_FIELDS)


def grade(case, result):
    """Exact values/types and expected source fields; phrase checks for prose.

    Expected citations must also be attached to the supporting evidence.
    Text checks are a reproducible proxy for support, not human entailment.
    """
    expected = {source_key(c) for c in case['expected_sources']}
    cited = {source_key(c) for c in result.get('citations', [])}
    evidence = result.get('evidence', [])
    supported = {source_key(e.get('citation', {})) for e in evidence}
    citation_ok = expected == cited and expected <= supported
    correct = result.get('answer_type') == case['expected_type']
    if 'expected_value' in case:
        correct = correct and result.get('value') == case['expected_value']
    if 'expected_text' in case:
        text = normalize(' '.join(e.get('text', '') for e in evidence if source_key(e.get('citation', {})) in expected))
        correct = correct and all(normalize(p) in text for p in case['expected_text'])
    if 'expected_upcoming_values' in case:
        correct = correct and [c['value'] for c in result.get('upcoming_changes', [])] == case['expected_upcoming_values']
    if 'expected_conflict' in case:
        correct = correct and bool(result.get('conflicts_detected')) == case['expected_conflict']
    if case['expected_type'] in {'not_found', 'clarification_needed'}:
        correct = correct and not evidence and not cited
    return {'answer_correct': bool(correct), 'citation_correct': citation_ok, 'passed': bool(correct and citation_ok)}


def hit_at_k(rows, expected, k):
    """At least one exact expected source clause is present in raw top-k."""
    keys = {(str(c['doc_id']), str(c['section'])) for c in expected}
    hits = {(str(meta.get('doc_id')), str(meta.get('section'))) for _, meta, _ in rows[:k]}
    return bool(keys & hits) if keys else None


def rate(values):
    values = list(values)
    return {'passed': sum(bool(v) for v in values), 'total': len(values),
            'pct': round(100 * sum(bool(v) for v in values) / len(values), 2) if values else None}


def percentile95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1] if values else None


def evaluate(cases, *, database=None, collection=None, model=None):
    sources, rules = service.snapshot(database)
    if set(sources) != {'RET-POL-2024', 'CIRC-2026-07', 'FAQ-2026-09'} or len(rules) != 15:
        raise ValueError('Expected the published seed corpus (3 sources, 15 rules). Use a separate seed environment if your live corpus has changed.')
    collection = get_collection() if collection is None else collection
    model = get_model() if model is None else model
    # Warm up embeddings and query infrastructure outside measured service calls.
    retrieval.ranked_chunks('RetailNova policy warmup', collection=collection, model=model)
    details = []
    for case in cases:
        start = time.perf_counter()
        try:
            result = service.retrieve_evidence(case['question'], as_of_date=case['as_of_date'], database=database, collection=collection, model=model)
            error = None
        except Exception as exc:
            result, error = {}, f'{type(exc).__name__}: {exc}'
        elapsed = round((time.perf_counter() - start) * 1000, 3)
        grade_result = grade(case, result) if not error else {'answer_correct':False, 'citation_correct':False, 'passed':False}
        expected = case['expected_sources']
        hits = {}
        raw_error = None
        if expected:
            try:
                rows = retrieval.ranked_chunks(case['question'], collection=collection, model=model)
                hits = {str(k): hit_at_k(rows, expected, k) for k in TOP_K}
                hits['all'] = hit_at_k(rows, expected, len(rows))
            except Exception as exc:
                raw_error = f'{type(exc).__name__}: {exc}'
                hits = {str(k): False for k in TOP_K} | {'all':False}
        details.append({**case, **grade_result, 'latency_ms':elapsed, 'error':error, 'raw_error':raw_error,
                        'raw_hit_at_k':hits, 'actual_type':result.get('answer_type'), 'actual_value':result.get('value'),
                        'actual_citations':result.get('citations', []), 'actual_evidence':result.get('evidence', []),
                        'actual_upcoming':result.get('upcoming_changes', []), 'actual_conflicts':result.get('conflicts_detected', [])})
    factual = [r for r in details if r['expected_type'] == 'retrieved_fact']
    abstention = [r for r in details if r['expected_type'] in {'retrieved_fact', 'not_found'}]
    unknown = [r for r in details if r['expected_type'] == 'not_found']
    times = [r['latency_ms'] for r in details]
    summary = {'cases':len(details), 'answer_correctness':rate(r['answer_correct'] for r in details),
               'citation_accuracy':rate(r['citation_correct'] for r in factual),
               'combined_pass':rate(r['passed'] for r in details),
               'abstention_accuracy':rate(r['error'] is None and ((r['actual_type']=='not_found') == (r['expected_type']=='not_found')) for r in abstention),
               'unanswerable_accuracy':rate(r['passed'] for r in unknown),
               'raw_clause_hit_rate':{k:rate(r['raw_hit_at_k'].get(k,False) for r in factual) for k in [*map(str, TOP_K), 'all']},
               'warm_service_latency_ms':{'p50':round(statistics.median(times),3), 'p95':percentile95(times)},
               'llm_calls_per_question':0, 'llm_tokens_per_question':0,
               'service_errors':sum(r['error'] is not None for r in details), 'raw_search_errors':sum(r['raw_error'] is not None for r in details)}
    return {'method':'Exact answer type/value; required phrases in cited evidence; exact doc/section/version/effective date. Raw clause hit at k=1,3,5,8 and all; warm single-process service latency, excluding diagnostic raw search. No LLM judge.',
            'scope':'Member 1 only; no personal tools, privacy, agent or HTTP tests. Citation phrase checks are not a human semantic audit.', 'summary':summary, 'cases':details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=MODULE_DIR/'storage'/'evaluation_results.json')
    args = parser.parse_args()
    cases = json.loads(CASES_PATH.read_text(encoding='utf-8'))
    report = evaluate(cases)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    for case in report['cases']:
        print(f"{'PASS' if case['passed'] else 'FAIL'} {case['id']} {case['question']} ({case['latency_ms']} ms)")
    print(json.dumps(report['summary'], indent=2))
    print(f'Report: {args.output}')
    if any(not c['passed'] or c['raw_error'] for c in report['cases']):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
