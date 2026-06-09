from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY")
    extract_model: str = os.getenv("ANTHROPIC_EXTRACT_MODEL", "claude-3-5-haiku-20241022")
    cypher_model: str = os.getenv("ANTHROPIC_CYPHER_MODEL", "claude-3-5-haiku-20241022")
    neo4j_uri: str = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user: str = os.getenv("NEO4J_USER", "neo4j")
    neo4j_password: str = os.getenv("NEO4J_PASSWORD", "knowledge-graph-password")
    embedding_model: str = os.getenv("KGB_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    similarity_threshold: float = float(os.getenv("KGB_SIMILARITY_THRESHOLD", "0.88"))
    chunk_token_target: int = int(os.getenv("KGB_CHUNK_TOKEN_TARGET", "1000"))


settings = Settings()
