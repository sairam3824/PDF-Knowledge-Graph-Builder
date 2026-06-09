from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from contextlib import contextmanager
from typing import Any

from neo4j import GraphDatabase
from neo4j.graph import Node, Path, Relationship

from kgb.config import settings
from kgb.models import ExtractedRelation, ResolvedEntity


RELATIONSHIP_TYPE = "RELATION"


@contextmanager
def driver():
    drv = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    try:
        yield drv
    finally:
        drv.close()


def init_schema() -> None:
    with driver() as drv:
        with drv.session() as session:
            session.run("CREATE CONSTRAINT entity_name_type IF NOT EXISTS FOR (e:Entity) REQUIRE (e.canonical_name, e.type) IS UNIQUE")
            session.run("CREATE CONSTRAINT dangling_reference_id IF NOT EXISTS FOR (d:DanglingReference) REQUIRE d.id IS UNIQUE")
            session.run("CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.canonical_name)")
            session.run("CREATE INDEX entity_type IF NOT EXISTS FOR (e:Entity) ON (e.type)")


def upsert_graph(entities: list[ResolvedEntity], relations: list[ExtractedRelation]) -> None:
    init_schema()
    with driver() as drv:
        with drv.session() as session:
            for entity in entities:
                session.execute_write(_merge_entity, entity.model_dump(mode="json"))
            for relation in relations:
                if relation.head and relation.tail and relation.evidence_quote:
                    session.execute_write(_merge_relation, relation.model_dump(mode="json"))


def _merge_entity(tx, entity: dict[str, Any]) -> None:
    tx.run(
        """
MERGE (e:Entity {canonical_name: $canonical_name, type: $type})
SET e.aliases = reduce(items = [], item IN coalesce(e.aliases, []) + $aliases | CASE WHEN item IN items THEN items ELSE items + item END),
    e.member_names = reduce(items = [], item IN coalesce(e.member_names, []) + $member_names | CASE WHEN item IN items THEN items ELSE items + item END),
    e.source_pdfs = reduce(items = [], item IN coalesce(e.source_pdfs, []) + $source_pdfs | CASE WHEN item IN items THEN items ELSE items + item END),
    e.evidence_quotes = reduce(items = [], item IN coalesce(e.evidence_quotes, []) + $evidence_quotes | CASE WHEN item IN items THEN items ELSE items + item END)
""",
        **entity,
    )


def _merge_relation(tx, relation: dict[str, Any]) -> None:
    rel_name = sanitize_relation(relation["relation"])
    params = {**relation, "relation": rel_name}
    endpoints = tx.run(
        """
MATCH (head:Entity {canonical_name: $head})
WITH collect(head) AS heads
MATCH (tail:Entity {canonical_name: $tail})
RETURN size(heads) AS heads, count(tail) AS tails
""",
        **params,
    ).single()
    if not endpoints or endpoints["heads"] == 0 or endpoints["tails"] == 0:
        _merge_dangling_reference(tx, params, "Missing canonical head or tail entity during relation upsert")
        return
    if endpoints["heads"] > 1 or endpoints["tails"] > 1:
        _merge_dangling_reference(
            tx,
            params,
            "Ambiguous canonical head or tail entity name (multiple nodes share canonical_name across types)",
        )
        return

    tx.run(
        """
MATCH (head:Entity {canonical_name: $head})
MATCH (tail:Entity {canonical_name: $tail})
MERGE (head)-[r:RELATION {relation: $relation, evidence_quote: $evidence_quote}]->(tail)
SET r.source_pdf = $source_pdf,
    r.chunk_id = $chunk_id,
    r.display = $relation
WITH head, tail, r
SET head.evidence_quotes = reduce(items = [], item IN coalesce(head.evidence_quotes, []) + [$evidence_quote] | CASE WHEN item IN items THEN items ELSE items + item END),
    tail.evidence_quotes = reduce(items = [], item IN coalesce(tail.evidence_quotes, []) + [$evidence_quote] | CASE WHEN item IN items THEN items ELSE items + item END),
    head.source_pdfs = reduce(items = [], item IN coalesce(head.source_pdfs, []) + [$source_pdf] | CASE WHEN item IN items THEN items ELSE items + item END),
    tail.source_pdfs = reduce(items = [], item IN coalesce(tail.source_pdfs, []) + [$source_pdf] | CASE WHEN item IN items THEN items ELSE items + item END)
""",
        **params,
    )


def _merge_dangling_reference(tx, relation: dict[str, Any], reason: str) -> None:
    issue_id = hashlib.sha1(
        f"{relation['head']}|{relation['relation']}|{relation['tail']}|{relation['evidence_quote']}".encode()
    ).hexdigest()
    tx.run(
        """
MERGE (d:DanglingReference {id: $id})
SET d.head = $head,
    d.relation = $relation,
    d.tail = $tail,
    d.evidence_quote = $evidence_quote,
    d.source_pdf = $source_pdf,
    d.chunk_id = $chunk_id,
    d.reason = $reason
""",
        id=issue_id,
        reason=reason,
        **relation,
    )


def sanitize_relation(relation: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", relation.strip().upper()).strip("_")
    return cleaned or "RELATED_TO"


def run_read_query(cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    _ensure_read_only(cypher)
    with driver() as drv:
        with drv.session() as session:
            result = session.run(cypher, parameters or {})
            return [record.data() for record in result]


def _ensure_read_only(cypher: str) -> None:
    cleaned = _normalize_cypher(cypher)
    forbidden = re.compile(
        r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|LOAD\s+CSV|CALL\s+dbms|CALL\s+apoc\.create)\b",
        re.IGNORECASE,
    )
    if not re.match(r"^(MATCH|OPTIONAL\s+MATCH|WITH|UNWIND|RETURN)\b", cleaned, re.IGNORECASE):
        raise ValueError("Only read-only Cypher queries starting with MATCH, OPTIONAL MATCH, WITH, UNWIND, or RETURN are allowed.")
    if forbidden.search(cleaned):
        raise ValueError("Only read-only Cypher queries are allowed from the web UI.")


def _normalize_cypher(cypher: str) -> str:
    without_comments = re.sub(r"//.*?$|/\*.*?\*/", "", cypher, flags=re.MULTILINE | re.DOTALL)
    statements = [statement.strip() for statement in without_comments.split(";") if statement.strip()]
    if not statements:
        raise ValueError("Cypher query is empty.")
    if len(statements) > 1:
        raise ValueError("Only one read-only Cypher statement is allowed.")
    return statements[0]


def graph_from_records(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[str, dict[str, Any]] = {}

    def visit(value: Any) -> None:
        if isinstance(value, Node):
            node_id = str(value.element_id)
            nodes[node_id] = {
                "id": node_id,
                "label": value.get("canonical_name", node_id),
                "type": value.get("type", "Entity"),
                "title": value.get("canonical_name", node_id),
                "evidence_quotes": value.get("evidence_quotes", []),
                "source_pdfs": value.get("source_pdfs", []),
            }
        elif isinstance(value, Relationship):
            start = str(value.start_node.element_id)
            end = str(value.end_node.element_id)
            visit(value.start_node)
            visit(value.end_node)
            edge_id = str(value.element_id)
            edges[edge_id] = {
                "id": edge_id,
                "from": start,
                "to": end,
                "label": value.get("relation", value.type),
                "evidence_quote": value.get("evidence_quote", ""),
                "source_pdf": value.get("source_pdf", ""),
                "arrows": "to",
            }
        elif isinstance(value, Path):
            for node in value.nodes:
                visit(node)
            for relationship in value.relationships:
                visit(relationship)
        elif isinstance(value, dict):
            for nested in value.values():
                visit(nested)
        elif isinstance(value, Iterable) and not isinstance(value, (str, bytes)):
            for nested in value:
                visit(nested)

    for record in records:
        visit(record)

    return {"nodes": list(nodes.values()), "edges": list(edges.values())}


def stats() -> dict[str, Any]:
    with driver() as drv:
        with drv.session() as session:
            nodes = session.run("MATCH (n:Entity) RETURN count(n) AS count").single()["count"]
            edges = session.run("MATCH (:Entity)-[r:RELATION]->(:Entity) RETURN count(r) AS count").single()["count"]
            dangling_count = session.run("MATCH (d:DanglingReference) RETURN count(d) AS count").single()["count"]
            top_degree = [
                dict(record)
                for record in session.run(
                    """
MATCH (n:Entity)
OPTIONAL MATCH (n)-[r:RELATION]-()
RETURN n.canonical_name AS name, n.type AS type, count(r) AS degree
ORDER BY degree DESC, name ASC
LIMIT 10
"""
                )
            ]
            duplicate_aliases = [
                dict(record)
                for record in session.run(
                    """
MATCH (n:Entity)
UNWIND coalesce(n.aliases, []) AS alias
WITH toLower(alias) AS alias, collect(n.canonical_name) AS names
WHERE size(names) > 1
RETURN alias, names
LIMIT 20
"""
                )
            ]
            dangling = [
                dict(record)
                for record in session.run(
                    """
MATCH (d:DanglingReference)
RETURN d.head AS head, d.relation AS relation, d.tail AS tail, d.source_pdf AS source_pdf, d.reason AS reason
ORDER BY d.source_pdf, d.head
LIMIT 20
"""
                )
            ]
    return {
        "nodes": nodes,
        "edges": edges,
        "dangling_count": dangling_count,
        "top_degree": top_degree,
        "duplicate_aliases": duplicate_aliases,
        "dangling_references": dangling,
    }
