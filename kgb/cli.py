from __future__ import annotations

from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table


app = typer.Typer(help="PDF Knowledge Graph Builder")
console = Console()


@app.command()
def ingest(
    path: Path = typer.Argument(..., exists=True, readable=True, help="PDF file or folder of PDFs."),
    dry_run: bool = typer.Option(False, help="Extract and resolve without writing to Neo4j."),
    limit_chunks: int | None = typer.Option(None, help="Limit chunks for smoke tests or cost control."),
) -> None:
    """Walk PDFs, extract knowledge graph facts, resolve entities, and write Neo4j."""
    from kgb.pipeline import ingest as run_ingest

    run_ingest(path, dry_run=dry_run, limit_chunks=limit_chunks)


@app.command()
def init_db() -> None:
    """Create Neo4j constraints and indexes."""
    from kgb.graph import init_schema

    init_schema()
    console.print("[green]Neo4j schema initialized.[/green]")


@app.command()
def stats() -> None:
    """Print graph counts and quality signals."""
    from kgb.graph import stats as graph_stats

    data = graph_stats()
    console.print(
        f"[bold]Nodes:[/bold] {data['nodes']}  "
        f"[bold]Edges:[/bold] {data['edges']}  "
        f"[bold]Dangling references:[/bold] {data['dangling_count']}"
    )

    table = Table(title="Top-degree entities")
    table.add_column("Name")
    table.add_column("Type")
    table.add_column("Degree", justify="right")
    for row in data["top_degree"]:
        table.add_row(row["name"], row["type"], str(row["degree"]))
    console.print(table)

    if data["duplicate_aliases"]:
        dupes = Table(title="Duplicate aliases")
        dupes.add_column("Alias")
        dupes.add_column("Canonical names")
        for row in data["duplicate_aliases"]:
            dupes.add_row(row["alias"], ", ".join(row["names"]))
        console.print(dupes)

    if data["dangling_references"]:
        dangling = Table(title="Dangling/reference warnings")
        dangling.add_column("Head")
        dangling.add_column("Relation")
        dangling.add_column("Tail")
        dangling.add_column("Source")
        dangling.add_column("Reason")
        for row in data["dangling_references"]:
            dangling.add_row(row["head"], row["relation"], row["tail"], row["source_pdf"], row["reason"])
        console.print(dangling)


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    """Run FastAPI and the browser UI."""
    uvicorn.run("kgb.web:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    app()
