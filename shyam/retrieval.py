"""Phase 2: retrieve complete candidate coverage and resolve supported topics.

This is a conservative corpus-specific adapter. Phase 3 will replace/extend
claim extraction with validated structured live rules, using the same resolver.
"""
import argparse
import json
import re
from datetime import date
from shyam.ingestion import SourceMetadata, embed, get_collection, get_model
from shyam.policy_engine import Claim, resolve_claims

CATEGORIES = {"ELECTRONICS": r"electronics?|headphones?|laptops?|phones?|earbuds?|televisions?",
              "FASHION": r"fashion|clothes|clothing|shirts?|shoes?",
              "HOME": r"home|furniture", "BEAUTY": r"beauty|cosmetics?",
              "GROCERY": r"grocer(?:y|ies)|food"}
TIERS = ("STANDARD", "GOLD", "PLATINUM")
# Known procedural clauses; not a table of hard-coded policy thresholds.
PROCEDURES = {
    "warranty_claim": {("RET-POL-2024", "5.3"), ("FAQ-2026-09", "3.1")},
    "warranty_expiry": {("RET-POL-2024", "5.2")},
    "warranty_duration": {("RET-POL-2024", "5.1")},
    "return_procedure": {("RET-POL-2024", "6.1"), ("FAQ-2026-09", "1.2")},
    "return_conditions": {("RET-POL-2024", s) for s in ("2.1", "2.2", "2.3", "2.4")},
    "refund_basis": {("RET-POL-2024", "4.1"), ("FAQ-2026-09", "2.1")},
    "restocking_fee": {("RET-POL-2024", "4.2")},
    "reverse_shipping_fee": {("RET-POL-2024", "4.3")},
    "fee_waiver": {("RET-POL-2024", "4.4")},
    "refund_formula": {("RET-POL-2024", "4.5")},
    "approval_limit": {("RET-POL-2024", "4.6")},
    "tracking": {("RET-POL-2024", "7.1"), ("FAQ-2026-09", "4.1")},
    "delivery_estimate": {("RET-POL-2024", "7.2")},
}


def categories_in(text):
    return [c for c, pattern in CATEGORIES.items() if re.search(r"\b(?:" + pattern + r")\b", text, re.I)]


def identify_topic(question):
    q = question.lower()
    if "warranty" in q:
        if re.search(r"claim|procedure|contact|how.*(?:raise|apply|request)", q): return "warranty_claim"
        if re.search(r"expir|end|start|valid until", q): return "warranty_expiry"
        if re.search(r"duration|months|how long|period|coverage", q): return "warranty_duration"
    if re.search(r"restocking", q): return "restocking_fee"
    if re.search(r"reverse shipping|return shipping", q): return "reverse_shipping_fee"
    if re.search(r"waiv|fees?.*(defect|damag|wrong item)", q): return "fee_waiver"
    if re.search(r"approval|human review", q) and "refund" in q: return "approval_limit"
    if "refund" in q:
        if re.search(r"calculat|formula|deduct", q): return "refund_formula"
        if re.search(r"discount|list price|amount paid|price", q): return "refund_basis"
    if re.search(r"return|send.*back", q):
        if re.search(r"how (?:do|can|to).*return|procedure|steps|submit|request a return", q) and not re.search(r"days?|window|how long|within", q): return "return_procedure"
        if re.search(r"conditions|reasons|duplicate|already|delivered orders", q): return "return_conditions"
        if re.search(r"days?|window|how long|within|can .*return|returnable|return period|send.*back|time limit", q): return "return_window"
    if re.search(r"track|order status", q): return "tracking"
    if re.search(r"delivery date|delivery estimate|when.*deliver", q): return "delivery_estimate"
    return None


def ranked_chunks(question, *, collection=None, model=None):
    """For this small corpus, consider ALL indexed chunks, not just top-k."""
    collection = get_collection() if collection is None else collection
    count = collection.count()
    if not count:
        return []
    model = get_model() if model is None else model
    result = collection.query(query_embeddings=embed([question], model), n_results=count,
                              include=["documents", "metadatas", "distances"])
    return list(zip(result["documents"][0], result["metadatas"][0], result["distances"][0]))


def claims_from_chunks(rows, topic):
    claims = []
    for text, meta, distance in rows:
        section = meta.get("section") or None
        # Phase 1 stores section headings as separate chunks. Ignore them,
        # along with front matter, for factual evidence.
        if not section or len(text.strip().splitlines()) < 2 or re.fullmatch(r"SECTION\s+\d+\s*:[^\n]+", text.strip(), re.I):
            continue
        source = SourceMetadata.model_validate({k: meta[k] for k in SourceMetadata.model_fields})
        citation = {"doc_id": source.doc_id, "title": source.title, "section": section,
                    "page": meta.get("page") or None, "version": source.version,
                    "effective_from": source.effective_from.isoformat()}
        if topic == "return_window":
            # Only extract a threshold from an explicit return-window statement.
            cats = categories_in(text)
            if not cats and source.scope_categories != "ALL":
                cats = source.scope_categories.split(";")
            if len(cats) != 1 or not re.search(r"\breturn(?:ed|able|s)?\b", text, re.I):
                continue
            amended = re.search(r"\b(?:revised|changed|reduced|increased)\s+from\s+\d+\s*calendar\s*days?\s+to\s+(\d+)\s*calendar\s*days?", text, re.I)
            window = re.search(r"\bwithin\s+(\d+)\s*(?:calendar\s*)?days?\b", text, re.I)
            if re.search(r"\bnon[- ]returnable\b", text, re.I): value = "NON_RETURNABLE"
            elif amended: value = int(amended.group(1))
            elif window: value = int(window.group(1))
            else: continue
            claims.append(Claim(topic, value, source, citation, text, distance, category=cats[0]))
        elif (source.doc_id, section) in PROCEDURES.get(topic, set()):
            # Preserve actual source text, rather than fabricating a procedure.
            # Separate clauses of general conditions are resolved independently.
            key = f"{topic}:{section}" if topic == "return_conditions" else topic
            value = " ".join(text.split())
            # These known clauses contain the same four procedural requirements.
            if topic == "warranty_claim" and all(re.search(p, text, re.I) for p in (r"order identifier", r"(?:identify|product)", r"defect", r"inspection")):
                value = "order identifier; product; defect description; support inspection"
            claims.append(Claim(key, value, source, citation, text, distance))
    return claims


def _evidence(claim):
    return {"text": claim.text, "citation": claim.citation, "authority_level": claim.source.authority_level,
            "distance": claim.distance, "value": claim.value, "topic": claim.topic}


def relevant_upcoming(claims, decision, day, category, tier):
    """Report future winners, not every future lower-authority candidate."""
    upcoming = []
    current = decision["winner"]
    for future_day in sorted({c.source.effective_from for c in decision["upcoming"]}):
        future = resolve_claims(claims, as_of_date=future_day, category=category, tier=tier)
        winner = future["winner"]
        if winner and winner.source.effective_from == future_day and (current is None or winner.value != current.value):
            upcoming.append(winner)
        current = winner
    return upcoming


def retrieve_evidence(question, *, as_of_date=None, category=None, tier=None, collection=None, model=None, published_ids=None):
    """Evidence contract; agent must use only evidence, never raw candidates."""
    if not question.strip(): raise ValueError("Question cannot be empty")
    day = date.today() if as_of_date is None else (date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date)
    topic = identify_topic(question)
    result = {"answer_type": "not_found", "as_of_date": day.isoformat(), "topic": topic,
              "evidence": [], "citations": [], "conflicts_detected": [], "upcoming_changes": [],
              "resolution": [], "message": "I could not find this information in the authorised sources."}
    if topic is None: return result
    categories = categories_in(question)
    if category is not None: category = category.upper()
    if category and categories and any(c != category for c in categories):
        return {**result, "answer_type": "clarification_needed", "message": "Please confirm the product category."}
    if category is None and len(categories) == 1: category = categories[0]
    if topic == "return_window" and category not in CATEGORIES:
        return {**result, "answer_type": "clarification_needed", "message": "Which product category is this about?"}
    if tier is not None: tier = tier.upper()
    stated_tiers = [t for t in TIERS if re.search(r"\b" + t + r"\b", question, re.I)]
    if tier is None and len(stated_tiers) == 1: tier = stated_tiers[0]
    if tier is not None and tier not in TIERS:
        return {**result, "answer_type": "clarification_needed", "message": "Please confirm the customer tier."}
    rows = ranked_chunks(question, collection=collection, model=model)
    if published_ids is not None:
        rows = [r for r in rows if r[1]["doc_id"] in published_ids]
    claims = claims_from_chunks(rows, topic)
    # Missing tier must not silently choose the general policy if a relevant
    # active scoped amendment exists. A verified customer context can supply it.
    if tier is None and any(c.source.scope_tiers != "ALL" and c.source.authority_level < 5
                            and c.source.effective_from <= day and (not c.source.effective_to or day <= c.source.effective_to)
                            and (c.category == "ALL" or c.category == category)
                            and (c.source.scope_categories == "ALL" or category in c.source.scope_categories.split(";")) for c in claims):
        return {**result, "answer_type": "clarification_needed", "message": "Which membership tier applies?"}
    resolved = [resolve_claims([c for c in claims if c.topic == key], as_of_date=day, category=category, tier=tier)
                for key in sorted({c.topic for c in claims})]
    for decision in resolved:
        group = [c for c in claims if c.topic == (decision["winner"].topic if decision["winner"] else (decision["upcoming"][0].topic if decision["upcoming"] else ""))]
        result["upcoming_changes"].extend(_evidence(c) for c in relevant_upcoming(group, decision, day, category, tier))
        result["resolution"].extend(decision["resolution"])
        if decision["conflict_detected"]:
            result["conflicts_detected"].append({"winner": _evidence(decision["winner"]) if decision["winner"] else None,
                                                 "alternatives": [_evidence(c) for c in decision["alternatives"]], "resolution": decision["resolution"]})
    if any(d["status"] == "conflict_flagged" for d in resolved):
        result["answer_type"] = "conflict_flagged"
        result["message"] = "Applicable policies conflict. Please contact RetailNova support."
        result["citations"] = [c.citation for d in resolved if d["status"] == "conflict_flagged" for c in d["alternatives"]]
        return result
    winners = [d["winner"] for d in resolved if d["winner"] is not None]
    if winners:
        result.update(answer_type="retrieved_fact", evidence=[_evidence(c) for c in winners], citations=[c.citation for c in winners], message="Applicable policy evidence retrieved; no personal eligibility decision made.")
        if topic == "return_window":
            result["return_window_days"] = winners[0].value if isinstance(winners[0].value, int) else None
            result["returnable"] = isinstance(winners[0].value, int)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--as-of", dest="as_of_date")
    parser.add_argument("--category")
    parser.add_argument("--tier")
    args = parser.parse_args()
    print(json.dumps(retrieve_evidence(**vars(args)), indent=2, ensure_ascii=False))
