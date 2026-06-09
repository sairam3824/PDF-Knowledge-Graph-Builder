from __future__ import annotations

import json
import re
from typing import Any

from anthropic import Anthropic

from kgb.config import settings
from kgb.models import ExtractedEntity, ExtractedRelation, ExtractionResult


EXTRACT_TOOL = {
    "name": "record_knowledge_graph_facts",
    "description": "Return entities and factual relations explicitly supported by the supplied PDF chunk.",
    "input_schema": {
        "type": "object",
        "properties": {
            "entities": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "type": {
                            "type": "string",
                            "enum": ["PERSON", "ORG", "CONCEPT", "PAPER", "METHOD", "DATASET"],
                        },
                        "aliases": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["name", "type", "aliases"],
                },
            },
            "relations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "head": {"type": "string"},
                        "relation": {"type": "string"},
                        "tail": {"type": "string"},
                        "evidence_quote": {"type": "string"},
                    },
                    "required": ["head", "relation", "tail", "evidence_quote"],
                },
            },
        },
        "required": ["entities", "relations"],
    },
}


CYPHER_TOOL = {
    "name": "write_cypher_query",
    "description": "Write a read-only Cypher query for the user's natural language graph question.",
    "input_schema": {
        "type": "object",
        "properties": {
            "cypher": {"type": "string"},
            "explanation": {"type": "string"},
        },
        "required": ["cypher", "explanation"],
    },
}


def _client() -> Anthropic:
    if not settings.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is required for extraction and natural language querying.")
    return Anthropic(api_key=settings.anthropic_api_key)


def _tool_input(message: Any, tool_name: str) -> dict[str, Any]:
    for block in message.content:
        if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool_name:
            return dict(block.input)
    text = "\n".join(getattr(block, "text", "") for block in message.content if getattr(block, "type", None) == "text")
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    raise RuntimeError(f"Anthropic response did not include tool output for {tool_name}.")


def extract_chunk(chunk_text: str, pdf_name: str, page_start: int, page_end: int) -> ExtractionResult:
    prompt = f"""
Extract a compact knowledge graph from this PDF text chunk.

Rules:
- Return only facts directly supported by the text.
- Every relation must include an exact evidence_quote copied from the chunk.
- Prefer stable canonical names, but include local aliases.
- Use relation names as short uppercase snake case, for example CITES, INTRODUCES, USES, EVALUATES_ON, COMPARES_TO, DISCUSSES.
- Omit uncertain or implied relations.

Source: {pdf_name}, pages {page_start}-{page_end}

Chunk:
{chunk_text}
""".strip()

    message = _client().messages.create(
        model=settings.extract_model,
        max_tokens=4096,
        temperature=0,
        tools=[EXTRACT_TOOL],
        tool_choice={"type": "tool", "name": EXTRACT_TOOL["name"]},
        messages=[{"role": "user", "content": prompt}],
    )
    data = _tool_input(message, EXTRACT_TOOL["name"])
    return ExtractionResult(
        entities=[ExtractedEntity(**entity) for entity in data.get("entities", [])],
        relations=[ExtractedRelation(**relation) for relation in data.get("relations", [])],
    )


def nl_to_cypher(question: str) -> dict[str, str]:
    schema = """
Neo4j schema:
(:Entity {
  canonical_name: string,
  type: PERSON|ORG|CONCEPT|PAPER|METHOD|DATASET,
  aliases: list<string>,
  source_pdfs: list<string>,
  evidence_quotes: list<string>
})
(:Entity)-[:RELATION {
  relation: string,
  evidence_quote: string,
  source_pdf: string,
  chunk_id: string
}]->(:Entity)

Only generate read-only Cypher. Use LIMIT 100 unless the user asks for a smaller limit.
For relation types, match generically with [r:RELATION] and filter r.relation when needed.
Return paths or node/relation rows when graph visualization would be useful.
""".strip()
    prompt = f"{schema}\n\nQuestion: {question}"
    message = _client().messages.create(
        model=settings.cypher_model,
        max_tokens=1200,
        temperature=0,
        tools=[CYPHER_TOOL],
        tool_choice={"type": "tool", "name": CYPHER_TOOL["name"]},
        messages=[{"role": "user", "content": prompt}],
    )
    data = _tool_input(message, CYPHER_TOOL["name"])
    cypher = enforce_read_only_cypher(data["cypher"])
    return {"cypher": cypher, "explanation": data.get("explanation", "")}


def enforce_read_only_cypher(cypher: str) -> str:
    cleaned = _normalize_cypher(cypher)
    forbidden = re.compile(
        r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|CALL\s+dbms|CALL\s+apoc\.create|LOAD\s+CSV)\b",
        re.IGNORECASE,
    )
    if not re.match(r"^(MATCH|OPTIONAL\s+MATCH|WITH|UNWIND|RETURN)\b", cleaned, re.IGNORECASE):
        raise ValueError("Only read-only Cypher queries starting with MATCH, OPTIONAL MATCH, WITH, UNWIND, or RETURN are allowed.")
    if forbidden.search(cleaned):
        raise ValueError("Generated Cypher was not read-only. Edit it manually before running.")
    if " limit " not in f" {cleaned.lower()} ":
        cleaned = f"{cleaned}\nLIMIT 100"
    return cleaned


def _normalize_cypher(cypher: str) -> str:
    without_comments = re.sub(r"//.*?$|/\*.*?\*/", "", cypher, flags=re.MULTILINE | re.DOTALL)
    statements = [statement.strip() for statement in without_comments.split(";") if statement.strip()]
    if not statements:
        raise ValueError("Cypher query is empty.")
    if len(statements) > 1:
        raise ValueError("Only one read-only Cypher statement is allowed.")
    return statements[0]
