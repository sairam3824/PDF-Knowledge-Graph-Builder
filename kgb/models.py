from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class EntityType(str, Enum):
    PERSON = "PERSON"
    ORG = "ORG"
    CONCEPT = "CONCEPT"
    PAPER = "PAPER"
    METHOD = "METHOD"
    DATASET = "DATASET"


class Chunk(BaseModel):
    chunk_id: str
    pdf_path: str
    pdf_name: str
    page_start: int
    page_end: int
    text: str


class ExtractedEntity(BaseModel):
    name: str
    type: EntityType
    aliases: list[str] = Field(default_factory=list)
    context: str = ""
    source_pdfs: list[str] = Field(default_factory=list)
    evidence_quotes: list[str] = Field(default_factory=list)


class ExtractedRelation(BaseModel):
    head: str
    relation: str
    tail: str
    evidence_quote: str
    source_pdf: str = ""
    chunk_id: str = ""


class ExtractionResult(BaseModel):
    entities: list[ExtractedEntity] = Field(default_factory=list)
    relations: list[ExtractedRelation] = Field(default_factory=list)


class ResolvedEntity(BaseModel):
    canonical_name: str
    type: EntityType
    aliases: list[str] = Field(default_factory=list)
    member_names: list[str] = Field(default_factory=list)
    source_pdfs: list[str] = Field(default_factory=list)
    evidence_quotes: list[str] = Field(default_factory=list)


class GraphPayload(BaseModel):
    entities: list[ResolvedEntity]
    relations: list[ExtractedRelation]
