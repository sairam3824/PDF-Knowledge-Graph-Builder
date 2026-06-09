from __future__ import annotations

from pathlib import Path

from rich.console import Console
from tqdm import tqdm

from kgb.anthropic_client import extract_chunk
from kgb.config import settings
from kgb.graph import upsert_graph
from kgb.models import ExtractedEntity, ExtractedRelation
from kgb.pdf import build_chunks, iter_pdf_paths
from kgb.resolution import resolve_entities


console = Console()


def ingest(path: Path, dry_run: bool = False, limit_chunks: int | None = None) -> None:
    pdf_paths = iter_pdf_paths(path)
    if not pdf_paths:
        raise FileNotFoundError(f"No PDFs found under {path}")

    chunks = []
    for pdf_path in pdf_paths:
        chunks.extend(build_chunks(pdf_path, settings.chunk_token_target))
    if limit_chunks is not None:
        chunks = chunks[:limit_chunks]

    console.print(f"[bold]Found {len(pdf_paths)} PDFs and built {len(chunks)} chunks.[/bold]")
    all_entities: list[ExtractedEntity] = []
    all_relations: list[ExtractedRelation] = []

    for chunk in tqdm(chunks, desc="Extracting entities/relations"):
        result = extract_chunk(chunk.text, chunk.pdf_name, chunk.page_start, chunk.page_end)
        for entity in result.entities:
            entity.context = chunk.text[:1200]
            entity.source_pdfs = [chunk.pdf_name]
        for relation in result.relations:
            relation.source_pdf = chunk.pdf_name
            relation.chunk_id = chunk.chunk_id
        all_entities.extend(result.entities)
        all_relations.extend(result.relations)

    console.print(f"Extracted [cyan]{len(all_entities)}[/cyan] entity mentions and [cyan]{len(all_relations)}[/cyan] relations.")
    resolved_entities, _ = resolve_entities(all_entities, all_relations)
    console.print(f"Resolved to [green]{len(resolved_entities)}[/green] canonical entities.")

    if dry_run:
        console.print("[yellow]Dry run enabled; skipping Neo4j writes.[/yellow]")
        return

    upsert_graph(resolved_entities, all_relations)
    console.print("[green]Graph upsert complete.[/green]")
