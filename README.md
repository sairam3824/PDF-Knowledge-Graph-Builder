# PDF Knowledge Graph Builder

Build an evidence-backed Neo4j knowledge graph from a folder of PDFs, then query it through a browser UI with natural language or hand-written Cypher.

The pipeline extracts PDF text with PyMuPDF, asks Claude for structured entities and relations, resolves duplicate entity mentions with local embeddings, writes the graph to Neo4j, and serves a FastAPI + vis-network interface for exploration.

```mermaid
flowchart LR
  A["PDFs"] --> B["PyMuPDF text extraction"]
  B --> C["Paragraph-aware chunks"]
  C --> D["Claude structured extraction"]
  D --> E["Local sentence embeddings"]
  E --> F["Entity resolution"]
  F --> G["Neo4j"]
  G --> H["FastAPI API"]
  H --> I["Browser graph UI"]
```

## Features

- PDF ingestion from one file or a whole directory.
- Structured LLM extraction with explicit evidence quotes for every relation.
- Local entity resolution using `sentence-transformers`, HDBSCAN, and cosine similarity.
- Durable Neo4j storage with constraints and indexes.
- Natural-language query generation with editable read-only Cypher.
- Browser visualization with result tables and node evidence inspection.

## Requirements

- Python 3.10 or newer.
- Docker, for the included Neo4j service.
- An Anthropic API key.

## Quickstart

Create a virtual environment and install the project.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Create your environment file.

```bash
cp .env.example .env
```

Edit `.env` and set `ANTHROPIC_API_KEY`.

Start Neo4j and initialize the schema.

```bash
docker compose up -d
kgb init-db
```

Add PDFs. You can use your own folder, or download the sample corpus.

```bash
python scripts/download_samples.py pdfs
```

Run a low-cost smoke test first.

```bash
kgb ingest ./pdfs --limit-chunks 3
```

Run a full ingest when the smoke test looks good.

```bash
kgb ingest ./pdfs
```

Start the web app.

```bash
kgb serve
```

Open `http://127.0.0.1:8000`.

## Configuration

The app reads settings from environment variables, usually through `.env`.

| Variable | Default | Purpose |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | none | Required for extraction and natural-language querying. |
| `ANTHROPIC_EXTRACT_MODEL` | `claude-3-5-haiku-20241022` | Model used for PDF chunk extraction. |
| `ANTHROPIC_CYPHER_MODEL` | `claude-3-5-haiku-20241022` | Model used for natural-language to Cypher generation. |
| `NEO4J_URI` | `bolt://localhost:7687` | Neo4j Bolt connection URI. |
| `NEO4J_USER` | `neo4j` | Neo4j username. |
| `NEO4J_PASSWORD` | `knowledge-graph-password` | Neo4j password used by `docker-compose.yml`. |
| `KGB_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Local sentence-transformer model for entity resolution. |
| `KGB_SIMILARITY_THRESHOLD` | `0.88` | Similarity cutoff for splitting weak entity clusters. |
| `KGB_CHUNK_TOKEN_TARGET` | `1000` | Approximate target size for PDF text chunks. |

## CLI

```bash
kgb init-db
kgb ingest ./pdfs
kgb ingest ./paper.pdf --dry-run --limit-chunks 5
kgb stats
kgb serve --host 127.0.0.1 --port 8000
```

`kgb stats` prints node and edge counts, top-degree entities, duplicate-alias warnings, and dangling relation endpoints that could not be attached during ingestion.

## Graph Schema

Entity nodes:

```cypher
(:Entity {
  canonical_name,
  type,
  aliases,
  member_names,
  source_pdfs,
  evidence_quotes
})
```

Relation edges:

```cypher
(:Entity)-[:RELATION {
  relation,
  evidence_quote,
  source_pdf,
  chunk_id,
  display
}]->(:Entity)
```

Relation names are stored in `r.relation` instead of dynamic relationship types. This keeps LLM-generated Cypher predictable and lets users filter relationships with normal property predicates.

## Natural-Language Querying

The web app sends the graph schema and your question to Claude, validates that the generated Cypher is read-only, runs it against Neo4j, and returns both a table and graph visualization. You can edit the generated Cypher before re-running it.

Example question:

```text
Show papers that discuss sparse attention and the methods they compare against
```

## Sample Corpus

`scripts/download_samples.py` downloads five open-access machine-learning papers:

- Attention Is All You Need, Vaswani et al., 2017.
- BERT, Devlin et al., 2018.
- Language Models are Few-Shot Learners, Brown et al., 2020.
- Retrieval-Augmented Generation, Lewis et al., 2020.
- Longformer, Beltagy et al., 2020.

## Troubleshooting

- If `kgb init-db` cannot connect, confirm Neo4j is running with `docker compose ps`.
- If ingestion fails before extraction, check that the input path exists and contains PDFs.
- If extraction fails with an Anthropic error, verify `ANTHROPIC_API_KEY` and the model names in `.env`.
- The first entity-resolution run may take longer because the embedding model is downloaded locally.
- PDF text extraction can be imperfect for tables, equations, scanned documents, and unusual layouts.

## Development

Run a syntax check:

```bash
python -m compileall kgb scripts
```

Build/install metadata includes the static browser assets under `kgb/static`, so editable and packaged installs both serve the UI.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
