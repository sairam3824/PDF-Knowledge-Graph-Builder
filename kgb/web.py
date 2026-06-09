from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from kgb.anthropic_client import enforce_read_only_cypher, nl_to_cypher
from kgb.graph import graph_from_records, run_read_query


STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="PDF Knowledge Graph Builder")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class AskRequest(BaseModel):
    question: str


class CypherRequest(BaseModel):
    cypher: str


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/ask")
def ask(request: AskRequest) -> dict[str, Any]:
    try:
        generated = nl_to_cypher(request.question)
        records = run_read_query(generated["cypher"])
        return {
            **generated,
            "rows": serialize_rows(records),
            "graph": graph_from_records(records),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cypher")
def cypher(request: CypherRequest) -> dict[str, Any]:
    try:
        query = enforce_read_only_cypher(request.cypher)
        records = run_read_query(query)
        return {"cypher": query, "rows": serialize_rows(records), "graph": graph_from_records(records)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/search")
def search(q: str = "", entity_type: str = "") -> dict[str, Any]:
    clauses = ["MATCH (n:Entity)"]
    where = []
    if q:
        where.append("(toLower(n.canonical_name) CONTAINS toLower($q) OR any(a IN coalesce(n.aliases, []) WHERE toLower(a) CONTAINS toLower($q)))")
    if entity_type:
        where.append("n.type = $entity_type")
    if where:
        clauses.append("WHERE " + " AND ".join(where))
    clauses.append("RETURN n LIMIT 100")
    records = run_read_query("\n".join(clauses), {"q": q, "entity_type": entity_type})
    return {"rows": serialize_rows(records), "graph": graph_from_records(records)}


def serialize_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_serialize_value(record) for record in records]


def _serialize_value(value: Any) -> Any:
    if hasattr(value, "items") and hasattr(value, "element_id"):
        return dict(value.items())
    if isinstance(value, dict):
        return {key: _serialize_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    if hasattr(value, "nodes") and hasattr(value, "relationships"):
        return {
            "nodes": [_serialize_value(node) for node in value.nodes],
            "relationships": [_serialize_value(rel) for rel in value.relationships],
        }
    return value
