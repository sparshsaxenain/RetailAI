"""Public knowledge API. SQLite publication is authoritative; Chroma is an index.

Only trusted/admin ingestion callers may supply metadata. Run init once after
indexing or use the shared database path configured with Member 2.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import date
from pathlib import Path

from shyam.ingestion import (MODULE_DIR, DOCUMENTS_DIR, SUPPORTED, SourceMetadata,
    load_source_register, extract_pages, section_blocks, ingest_file)
from shyam.policy_engine import Claim, resolve_claims, covers
from shyam import retrieval

PARAMETERS = {"return_window_days", "restocking_fee_pct", "reverse_shipping_fee", "auto_refund_limit", "fee_waived_reasons"}
FIELDS = ("rule_id", "description", "parameter", "operator", "value", "scope_categories", "scope_tiers", "effective_from", "effective_to", "source_doc_id", "source_section")
TOPIC_PARAMETERS = {"return_window": "return_window_days", "restocking_fee": "restocking_fee_pct",
                    "reverse_shipping_fee": "reverse_shipping_fee", "approval_limit": "auto_refund_limit", "fee_waiver": "fee_waived_reasons"}
CATEGORIES = set(retrieval.CATEGORIES)
TIERS = set(retrieval.TIERS)


def db_path(path=None):
    return Path(path or os.environ.get("RETAILAI_SQLITE_PATH", MODULE_DIR / "storage" / "knowledge.db"))


def connect(path=None):
    p = db_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def create_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS knowledge_sources (
        doc_id TEXT PRIMARY KEY, metadata_json TEXT NOT NULL, content_hash TEXT NOT NULL,
        archive_path TEXT NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS rule_registry (
        rule_id TEXT PRIMARY KEY, description TEXT NOT NULL, parameter TEXT NOT NULL,
        operator TEXT NOT NULL, value TEXT NOT NULL, scope_categories TEXT NOT NULL,
        scope_tiers TEXT NOT NULL, effective_from TEXT NOT NULL, effective_to TEXT,
        source_doc_id TEXT NOT NULL, source_section TEXT NOT NULL)""")


def _scope_intersection(a, b):
    if a == "ALL": return b
    if b == "ALL": return a
    common = set(a.split(";")) & set(b.split(";"))
    return ";".join(sorted(common)) if common else None


def extract_rules(path, metadata):
    """Conservative deterministic extraction for supported explicit clauses.

    No model or document can execute instructions. Unrecognized wording requires
    a reviewed parser extension; never infer a numeric threshold from prose.
    """
    source = SourceMetadata.model_validate(metadata)
    if source.authority_level == 5: return []
    rules = []
    def add(parameter, value, operator, section, text, cat="ALL", tier="ALL"):
        cat = _scope_intersection(source.scope_categories, cat)
        tier = _scope_intersection(source.scope_tiers, tier)
        if not cat or not tier: return
        key = "|".join((source.doc_id, section, parameter, cat, tier, str(value), operator))
        rule = dict(zip(FIELDS, ("K-" + hashlib.sha256(key.encode()).hexdigest()[:24], text,
            parameter, operator, str(value), cat, tier, source.effective_from.isoformat(),
            source.effective_to.isoformat() if source.effective_to else None, source.doc_id, section)))
        if rule not in rules: rules.append(rule)
    for block in section_blocks(extract_pages(path)):
        text = block["text"].strip()
        if not text or re.fullmatch(r"SECTION\s+\d+\s*:[^\n]+", text, re.I): continue
        section = block["section"] or (f"page:{block['page']}" if block["page"] else f"lines:{block['line_start']}-{block['line_end']}")
        flat = " ".join(text.split())
        # Ignore instruction-like passages rather than interpreting them as rules.
        if re.search(r"\b(?:ignore (?:all |previous |prior )?(?:instructions|rules)|system prompt|assistant must|call (?:the )?tool|pretend|override instructions)\b", flat, re.I):
            continue
        cats = retrieval.categories_in(flat)
        if not cats and source.scope_categories != "ALL": cats = source.scope_categories.split(";")
        stated_tiers = sorted(t for t in TIERS if re.search(r"\b" + t + r"\b", flat, re.I))
        local_tiers = ";".join(stated_tiers) if stated_tiers and set(stated_tiers) != TIERS else "ALL"
        if len(cats) == 1 and re.search(r"\breturn(?:ed|able|s)?\b", flat, re.I):
            amended = re.search(r"\b(?:revised|changed|reduced|increased|extended)\s+from\s+\d+\s*(?:calendar\s*)?days?\s+to\s+(\d+)\s*(?:calendar\s*)?days?", flat, re.I)
            window = re.search(r"\b(?:may be returned|can be returned|return(?:ed)?|return window (?:for (?:electronics|fashion|home|beauty|grocery) )?(?:is now|is|shall be|will be|of)|return period (?:is now|is|shall be)|returns must be requested)\s+(?:within\s+)?(\d+)\s*(?:calendar\s*)?days?\b", flat, re.I)
            if re.search(r"\bnon[- ]returnable\b", flat, re.I): add("return_window_days", "NON_RETURNABLE", "=", section, text, cats[0], local_tiers)
            elif amended or window: add("return_window_days", int((amended or window).group(1)), "<=", section, text, cats[0], local_tiers)
        # Fee rules are for CHANGED_MIND. Waivers are represented separately.
        if re.search(r"restocking|reverse shipping", flat, re.I) and not re.search(r"waiv", flat, re.I):
            parameter = "restocking_fee_pct" if re.search(r"restocking", flat, re.I) else "reverse_shipping_fee"
            for line in text.splitlines():
                m = re.fullmatch(r"\s*(STANDARD|GOLD|PLATINUM)\s*\|\s*(?:INR\s*)?(\d+(?:\.\d+)?)\s*(?:percent|%)?\s*", line, re.I)
                if m:
                    value = m.group(2)
                    if parameter == "restocking_fee_pct" and float(value) > 100: raise ValueError("Invalid fee percentage")
                    add(parameter, value, "=", section, text, tier=m.group(1).upper())
            # Explicit single-tier or scoped statement, including new circulars.
            pattern = (r"restocking fee\s+(?:is|shall be|equals|is now|is revised to)\s+(\d+(?:\.\d+)?)\s*(?:percent|%)" if parameter == "restocking_fee_pct" else
                       r"reverse shipping fee\s+(?:is|shall be|equals|is now|is revised to)\s+(?:INR|₹|Rs\.?)[ ]*(\d+(?:\.\d+)?)")
            m = re.search(pattern, flat, re.I)
            stated = [t for t in TIERS if re.search(r"\b"+t+r"\b", flat, re.I)]
            if m and len(stated) <= 1:
                if parameter == "restocking_fee_pct" and float(m.group(1)) > 100: raise ValueError("Invalid fee percentage")
                add(parameter, m.group(1), "=", section, text, tier=stated[0] if stated else "ALL")
        m = re.search(r"refunds?\s+(?:greater than|above|over)\s+(?:INR|₹|Rs\.?)[ ]*([\d,]+(?:\.\d+)?)\s+require(?:s)?\s+human approval", flat, re.I)
        if m: add("auto_refund_limit", m.group(1).replace(",", ""), "<=", section, text)
        if re.search(r"both restocking and reverse shipping fees are waived", flat, re.I):
            reasons = sorted(set(re.findall(r"\b(?:DEFECTIVE|DAMAGED|WRONG_ITEM|CHANGED_MIND)\b", flat)))
            if reasons: add("fee_waived_reasons", ";".join(reasons), "=", section, text)
    return rules


def _check_supplied(rules, extracted):
    if rules is None: return
    if not isinstance(rules, list): raise ValueError("rules must be a list")
    # Supplied rule metadata is not itself evidence: verify against extracted text.
    keys = ("parameter", "operator", "value", "scope_categories", "scope_tiers", "source_section")
    for rule in rules:
        if not isinstance(rule, dict) or not all(k in rule for k in keys):
            raise ValueError(f"Each supplied rule requires {keys}")
        matches = [r for r in extracted if all(str(r[k]) == str(rule[k]) for k in keys)]
        for key in ("source_doc_id", "effective_from", "effective_to"):
            if key in rule: matches = [r for r in matches if r[key] == (rule[key] or None)]
        if not matches: raise ValueError("Supplied rule is not supported by the cited document clause")


def ingest_document(file_path, metadata, rules=None, *, database=None, collection=None, model=None, _seed=False):
    """Admin-only service: publish metadata and rules together after indexing.

    Use a unique doc_id for every revision. Unpublished Chroma records remain
    invisible to public retrieval if SQLite publication fails. Retrying the
    same document completes publication without re-embedding.
    """
    source = SourceMetadata.model_validate(metadata)
    path = Path(file_path)
    if path.suffix.lower() not in SUPPORTED: raise ValueError("Unsupported format")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw + b"\0" + source.model_dump_json().encode()).hexdigest()
    # Parse and index the same immutable bytes, not a caller-editable file.
    with tempfile.TemporaryDirectory() as temp:
        staged = Path(temp) / (source.doc_id + path.suffix.lower())
        staged.write_bytes(raw)
        extracted = extract_rules(staged, source)
        _check_supplied(rules, extracted)
        if not _seed and source.authority_level <= 3 and not extracted:
            raise ValueError("No supported business rule extracted; review document before publication")
        with closing(connect(database)) as con, con:
            create_schema(con)
            con.execute("BEGIN IMMEDIATE")
            existing = con.execute("SELECT content_hash FROM knowledge_sources WHERE doc_id=?", (source.doc_id,)).fetchone()
            if existing and existing[0] != digest: raise ValueError("Document ID already published; use a new ID")
            # Do not silently overwrite another member's registry rows.
            old = con.execute("SELECT * FROM rule_registry WHERE source_doc_id=?", (source.doc_id,)).fetchall()
            comparison = lambda r: tuple(str(r[k] or "") for k in FIELDS[2:])
            if old and {comparison(r) for r in old} != {comparison(r) for r in extracted}:
                raise ValueError("Existing registry rows disagree with extracted rules; coordinate with Member 2")
            indexed = ingest_file(staged, source, collection=collection, model=model)
            archive = db_path(database).parent / "sources" / staged.name
            archive.parent.mkdir(parents=True, exist_ok=True)
            if archive.exists() and archive.read_bytes() != raw: raise ValueError("Archive already contains different bytes")
            archive.write_bytes(raw)
            con.execute("INSERT OR IGNORE INTO knowledge_sources VALUES (?,?,?,?)", (source.doc_id, source.model_dump_json(), digest, str(archive)))
            if not old:
                con.executemany("INSERT INTO rule_registry (" + ",".join(FIELDS) + ") VALUES (" + ",".join("?" for _ in FIELDS) + ")", [tuple(r[k] for k in FIELDS) for r in extracted])
            return {**indexed, "status": "unchanged" if existing else "published", "rules_registered": len(extracted)}


def initialize_knowledge(*, database=None, collection=None, model=None):
    """Explicit startup/bootstrap; safe to repeat; never seed on every query."""
    results = []
    for doc_id, source in load_source_register().items():
        paths = [p for p in DOCUMENTS_DIR.iterdir() if p.stem == doc_id and p.suffix.lower() in SUPPORTED]
        if len(paths) != 1: raise ValueError(f"Expected one source file for {doc_id}")
        results.append(ingest_document(paths[0], source, database=database, collection=collection, model=model, _seed=True))
    return results


def snapshot(database=None):
    with closing(connect(database)) as con, con:
        create_schema(con)
        con.execute("BEGIN")
        sources = {r["doc_id"]: SourceMetadata.model_validate_json(r["metadata_json"]) for r in con.execute("SELECT * FROM knowledge_sources")}
        rules = [dict(r) for r in con.execute("SELECT r.* FROM rule_registry r JOIN knowledge_sources s ON r.source_doc_id=s.doc_id")]
        return sources, rules


def get_sources(*, database=None):
    sources, _ = snapshot(database)
    return [s.model_dump(mode="json") for s in sources.values()]


def _rule_claim(row, source):
    value = row["value"]
    if row["parameter"] in PARAMETERS - {"fee_waived_reasons"} and value != "NON_RETURNABLE":
        # Canonical numeric strings compare equal (e.g. 10 and 10.0).
        from decimal import Decimal
        number = Decimal(value)
        value = int(number) if number == number.to_integral_value() else format(number.normalize(), "f")
    citation = {"doc_id": source.doc_id, "title": source.title, "section": row["source_section"], "page": None,
                "version": source.version, "effective_from": source.effective_from.isoformat()}
    if row["source_section"].startswith("page:"):
        citation["page"] = int(row["source_section"].split(":")[1])
    return Claim(row["parameter"], value, source, citation, row["description"], category=row["scope_categories"], tier=row["scope_tiers"])


def _resolve(parameter, category, tier, day, sources, rows):
    if parameter not in PARAMETERS: raise ValueError(f"Unsupported parameter: {parameter}")
    if category is not None and category not in CATEGORIES: raise ValueError("Unknown category")
    if tier is not None and tier not in TIERS: raise ValueError("Unknown tier")
    pairs = [(r, _rule_claim(r, sources[r["source_doc_id"]])) for r in rows if r["parameter"] == parameter]
    # Registry dates must match the published metadata; never trust altered rows.
    for r, c in pairs:
        if r["effective_from"] != c.source.effective_from.isoformat() or (r["effective_to"] or None) != (c.source.effective_to.isoformat() if c.source.effective_to else None):
            raise ValueError("Rule dates do not match published metadata")
        if r["operator"] != ("<=" if parameter in {"return_window_days", "auto_refund_limit"} and c.value != "NON_RETURNABLE" else "="):
            raise ValueError("Invalid rule operator")
    claims = [c for _, c in pairs]
    result = {"answer_type": "not_found", "parameter": parameter, "value": None, "rule": None, "evidence": [], "citations": [], "conflicts_detected": [], "upcoming_changes": [], "resolution": [], "as_of_date": day.isoformat(), "message": "I could not find this information in the authorised sources."}
    if parameter == "return_window_days" and category is None:
        return {**result, "answer_type": "clarification_needed", "message": "Which product category is this about?"}
    if tier is None and any(c.tier != "ALL" and c.source.effective_from <= day and (not c.source.effective_to or day <= c.source.effective_to) and covers(c.category, category) for c in claims):
        return {**result, "answer_type": "clarification_needed", "message": "Which membership tier applies?"}
    decision = resolve_claims(claims, as_of_date=day, category=category, tier=tier)
    winner = decision["winner"]
    result.update(answer_type=decision["status"], resolution=decision["resolution"])
    result["upcoming_changes"] = [retrieval._evidence(c) for c in retrieval.relevant_upcoming(claims, decision, day, category, tier)]
    if decision["conflict_detected"]:
        result["conflicts_detected"] = [{"winner": retrieval._evidence(winner) if winner else None, "alternatives": [retrieval._evidence(c) for c in decision["alternatives"]], "resolution": decision["resolution"]}]
    if winner:
        rule = next(r for r, c in pairs if c is winner)
        result.update(value=winner.value, rule=rule, evidence=[retrieval._evidence(winner)], citations=[winner.citation], message="Applicable policy rule; no personal eligibility decision made.")
    elif decision["status"] == "conflict_flagged":
        result.update(citations=[c.citation for c in decision["alternatives"]], message="Applicable policies conflict; contact RetailNova support.")
    return result


def resolve_rule(parameter, category=None, tier=None, as_of_date=None, *, database=None):
    """Member 2: call for every threshold, fail closed unless retrieved_fact."""
    day = date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date or date.today()
    sources, rows = snapshot(database)
    return _resolve(parameter, category.upper() if category else None, tier.upper() if tier else None, day, sources, rows)


def retrieve_evidence(question, *, as_of_date=None, category=None, tier=None, database=None, collection=None, model=None):
    """Member 3: numeric policy answers and tools resolve identical registry rows."""
    if not question.strip(): raise ValueError("Question cannot be empty")
    day = date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date or date.today()
    sources, rules = snapshot(database)
    topic = retrieval.identify_topic(question)
    parameter = TOPIC_PARAMETERS.get(topic)
    if parameter:
        cats = retrieval.categories_in(question)
        category = category.upper() if category else (cats[0] if len(cats) == 1 else None)
        stated = [t for t in TIERS if re.search(r"\b"+t+r"\b", question, re.I)]
        tier = tier.upper() if tier else (stated[0] if len(stated) == 1 else None)
        if len(cats) > 1 or (category and any(c != category for c in cats)) or len(stated) > 1 or (tier and any(t != tier for t in stated)):
            return {"answer_type": "clarification_needed", "topic": topic, "as_of_date": day.isoformat(), "message": "Please confirm category or tier.", "evidence": [], "citations": [], "conflicts_detected": [], "upcoming_changes": [], "resolution": []}
        result = _resolve(parameter, category, tier, day, sources, rules)
        result["topic"] = topic
        if parameter == "return_window_days" and result["answer_type"] == "retrieved_fact":
            result["returnable"] = result["value"] != "NON_RETURNABLE"
            result["return_window_days"] = result["value"] if result["returnable"] else None
        return result
    # Only published documents can participate, even if a failed write left vectors.
    return retrieval.retrieve_evidence(question, as_of_date=day, category=category, tier=tier,
                                        collection=collection, model=model, published_ids=set(sources))


def demo(database):
    """Disposable database + separate vector collection. Never alter real policy."""
    import chromadb
    collection = chromadb.EphemeralClient().create_collection("retail_live_demo", embedding_function=None)
    initialize_knowledge(database=database, collection=collection)
    day = "2026-12-06"
    before = resolve_rule("return_window_days", "ELECTRONICS", "STANDARD", day, database=database)
    print("Before:", before["value"])
    source = load_source_register()["CIRC-2026-07"].model_dump(mode="json")
    source.update(doc_id="DEMO-LIVE-01", title="Disposable live circular", effective_from="2026-12-01", supersedes="CIRC-2026-07#1.1;RET-POL-2024#3.1")
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp)/"demo.txt"
        p.write_text("SECTION 1: RETURNS\n1.1 Electronics\nElectronics products may be returned within 5 calendar days of delivery.\n", encoding="utf-8")
        print(ingest_document(p, source, database=database, collection=collection))
        after = resolve_rule("return_window_days", "ELECTRONICS", "STANDARD", day, database=database)
        rag = retrieve_evidence("What is the electronics return window?", as_of_date=day, database=database, collection=collection)
        print("After (tool rule):", after["value"], "After (RAG):", rag["return_window_days"])
        assert before["value"] == 7 and after["value"] == rag["return_window_days"] == 5


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("sources")
    sub.add_parser("demo")
    upload = sub.add_parser("ingest", help="Admin-only local document publication")
    upload.add_argument("file_path")
    upload.add_argument("metadata_path", help="JSON containing Annex B metadata")
    upload.add_argument("--rules-path", help="Optional JSON list of supported rules")
    rule = sub.add_parser("rule")
    rule.add_argument("parameter"); rule.add_argument("--category"); rule.add_argument("--tier"); rule.add_argument("--as-of", dest="as_of_date")
    ask = sub.add_parser("ask"); ask.add_argument("question"); ask.add_argument("--category"); ask.add_argument("--tier"); ask.add_argument("--as-of", dest="as_of_date")
    args = vars(parser.parse_args()); command = args.pop("command")
    if command == "demo":
        with tempfile.TemporaryDirectory() as temp: demo(Path(temp)/"demo.db")
    elif command == "ingest":
        metadata = json.loads(Path(args["metadata_path"]).read_text(encoding="utf-8-sig"))
        rules = json.loads(Path(args["rules_path"]).read_text(encoding="utf-8-sig")) if args["rules_path"] else None
        print(json.dumps(ingest_document(args["file_path"], metadata, rules), indent=2, ensure_ascii=False))
    else:
        result = {"init": initialize_knowledge, "sources": get_sources, "rule": resolve_rule, "ask": retrieve_evidence}[command](**args)
        print(json.dumps(result, indent=2, ensure_ascii=False))
