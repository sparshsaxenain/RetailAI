"""Deterministic Annex A precedence, independent of embeddings or LLMs."""
from dataclasses import dataclass
from datetime import date
from shyam.ingestion import SourceMetadata


@dataclass(frozen=True)
class Claim:
    topic: str
    value: str | int | bool
    source: SourceMetadata
    citation: dict
    text: str
    distance: float = 0.0
    category: str = "ALL"
    tier: str = "ALL"


def covers(scope, value):
    return scope == "ALL" or (value is not None and value in scope.split(";"))


def matches_scope(claim, category, tier):
    return (covers(claim.source.scope_categories, category)
            and covers(claim.source.scope_tiers, tier)
            and covers(claim.category, category)
            and covers(claim.tier, tier))


def supersedes(a, b):
    if a.source.authority_level not in (1, 2) or a.source.doc_id == b.source.doc_id:
        return False
    if a.source.effective_from < b.source.effective_from:
        return False
    targets = [x.strip() for x in a.source.supersedes.split(";") if x.strip()]
    for target in targets:
        doc_id, sep, clause = target.partition("#")
        section = b.citation.get("section") or ""
        if doc_id == b.source.doc_id and (not sep or (clause and (section == clause or section.startswith(clause + ".")))):
            return True
    return False


def resolve_claims(claims, *, as_of_date, category=None, tier=None):
    """Resolve one comparable policy topic; never compare unrelated clauses."""
    claims = list(claims)
    if len({c.topic for c in claims}) > 1:
        raise ValueError("Resolve one policy topic at a time")
    day = date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date
    category = category.upper() if category else None
    tier = tier.upper() if tier else None
    scoped = [c for c in claims if c.source.authority_level < 5 and matches_scope(c, category, tier)]
    future = [c for c in scoped if c.source.effective_from > day]
    active = [c for c in scoped if c.source.effective_from <= day and
              (c.source.effective_to is None or day <= c.source.effective_to)]
    # Keep all differing claims in the audit, even when precedence resolves them.
    conflict = len({(type(c.value).__name__, c.value) for c in active}) > 1
    result = {"status": "not_found", "winner": None, "alternatives": [],
              "conflict_detected": conflict, "resolution": [], "upcoming": future}
    if not active:
        return result
    edges = {i: [j for j, other in enumerate(active) if i != j and supersedes(c, other)]
             for i, c in enumerate(active)}
    def cycle(i, path):
        return i in path or any(cycle(j, path | {i}) for j in edges[i])
    if any(cycle(i, set()) for i in edges):
        return {**result, "status": "conflict_flagged", "alternatives": active,
                "conflict_detected": True, "resolution": ["Cyclic supersession; contact support"]}
    removed = {j for targets in edges.values() for j in targets}
    remaining = [c for i, c in enumerate(active) if i not in removed]
    if removed:
        result["resolution"].append("Explicit supersession (step 2)")
    best_authority = min(c.source.authority_level for c in remaining)
    if any(c.source.authority_level != best_authority for c in remaining):
        result["resolution"].append("Higher authority (step 3)")
    remaining = [c for c in remaining if c.source.authority_level == best_authority]
    newest = max(c.source.effective_from for c in remaining)
    if any(c.source.effective_from != newest for c in remaining):
        result["resolution"].append("Later effective date at equal authority (step 4)")
    remaining = [c for c in remaining if c.source.effective_from == newest]
    if len({(type(c.value).__name__, c.value) for c in remaining}) > 1:
        return {**result, "status": "conflict_flagged", "alternatives": remaining,
                "resolution": result["resolution"] + ["Unresolved conflict; contact support (step 5)"]}
    winner = min(remaining, key=lambda c: (c.distance, c.source.doc_id, c.citation.get("section") or ""))
    return {**result, "status": "retrieved_fact", "winner": winner,
            "alternatives": [c for c in active if c is not winner],
            "resolution": result["resolution"] or ["Applicable source; no precedence tie"]}
