from __future__ import annotations

import hashlib
from pathlib import Path

import fitz

from kgb.models import Chunk


def iter_pdf_paths(root: Path) -> list[Path]:
    if root.is_file() and root.suffix.lower() == ".pdf":
        return [root]
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")


def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
    pages: list[tuple[int, str]] = []
    with fitz.open(pdf_path) as doc:
        for index, page in enumerate(doc, start=1):
            text = page.get_text("text")
            pages.append((index, normalize_text(text)))
    return pages


def normalize_text(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\x00", " ").splitlines()]
    return "\n".join(lines).strip()


def estimate_tokens(text: str) -> int:
    # A lightweight tokenizer estimate keeps ingestion dependency-free.
    return max(1, len(text.split()) * 4 // 3)


def paragraph_chunks(text: str, target_tokens: int) -> list[str]:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for paragraph in paragraphs:
        paragraph_tokens = estimate_tokens(paragraph)
        if current and current_tokens + paragraph_tokens > target_tokens:
            chunks.append("\n\n".join(current))
            current = []
            current_tokens = 0

        if paragraph_tokens > target_tokens:
            sentences = paragraph.replace(". ", ".\n").splitlines()
            for sentence in sentences:
                sentence = sentence.strip()
                if not sentence:
                    continue
                sentence_tokens = estimate_tokens(sentence)
                if current and current_tokens + sentence_tokens > target_tokens:
                    chunks.append("\n\n".join(current))
                    current = []
                    current_tokens = 0
                current.append(sentence)
                current_tokens += sentence_tokens
            continue

        current.append(paragraph)
        current_tokens += paragraph_tokens

    if current:
        chunks.append("\n\n".join(current))
    return chunks


def build_chunks(pdf_path: Path, target_tokens: int = 1000) -> list[Chunk]:
    page_chunks: list[Chunk] = []
    for page_number, page_text in extract_pages(pdf_path):
        for index, chunk_text in enumerate(paragraph_chunks(page_text, target_tokens)):
            digest = hashlib.sha1(f"{pdf_path}:{page_number}:{index}:{chunk_text[:80]}".encode()).hexdigest()[:12]
            page_chunks.append(
                Chunk(
                    chunk_id=f"{pdf_path.stem}-{page_number}-{index}-{digest}",
                    pdf_path=str(pdf_path),
                    pdf_name=pdf_path.name,
                    page_start=page_number,
                    page_end=page_number,
                    text=chunk_text,
                )
            )
    return page_chunks
