from __future__ import annotations

import os
from collections import defaultdict

import hdbscan
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from kgb.config import settings
from kgb.models import ExtractedEntity, ExtractedRelation, ResolvedEntity


def normalize_name(name: str) -> str:
    return " ".join(name.strip().lower().split())


def entity_context(entity: ExtractedEntity) -> str:
    aliases = ", ".join(entity.aliases)
    return f"{entity.name} ({entity.type.value}). Aliases: {aliases}. Context: {entity.context}"


def resolve_entities(
    entities: list[ExtractedEntity],
    relations: list[ExtractedRelation],
    similarity_threshold: float | None = None,
) -> tuple[list[ResolvedEntity], dict[str, str]]:
    if not entities:
        return [], {}

    threshold = settings.similarity_threshold if similarity_threshold is None else similarity_threshold
    grouped: dict[str, list[ExtractedEntity]] = defaultdict(list)
    for entity in entities:
        grouped[entity.type.value].append(entity)

    os.environ.setdefault("USE_TF", "0")
    os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/kgb-matplotlib")
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(settings.embedding_model)
    resolved: list[ResolvedEntity] = []
    alias_to_canonical: dict[str, str] = {}

    for entity_type, typed_entities in grouped.items():
        texts = [entity_context(entity) for entity in typed_entities]
        embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        labels = _cluster_labels(embeddings)
        clusters: dict[int, list[int]] = defaultdict(list)
        for index, label in enumerate(labels):
            clusters[int(label)].append(index)

        for label, indexes in clusters.items():
            if label == -1:
                for index in indexes:
                    merged = _merge_entity_group([typed_entities[index]], entity_type)
                    resolved.append(merged)
                    _add_aliases(alias_to_canonical, merged)
                continue

            group = _split_low_similarity_group(indexes, embeddings, threshold)
            for sub_indexes in group:
                members = [typed_entities[index] for index in sub_indexes]
                merged = _merge_entity_group(members, entity_type)
                resolved.append(merged)
                _add_aliases(alias_to_canonical, merged)

    for relation in relations:
        relation.head = alias_to_canonical.get(normalize_name(relation.head), relation.head)
        relation.tail = alias_to_canonical.get(normalize_name(relation.tail), relation.tail)

    return resolved, alias_to_canonical


def _cluster_labels(embeddings: np.ndarray) -> np.ndarray:
    if len(embeddings) < 3:
        return np.arange(len(embeddings))
    clusterer = hdbscan.HDBSCAN(min_cluster_size=2, min_samples=1, metric="euclidean")
    return clusterer.fit_predict(embeddings)


def _split_low_similarity_group(indexes: list[int], embeddings: np.ndarray, threshold: float) -> list[list[int]]:
    if len(indexes) < 2:
        return [indexes]

    sims = cosine_similarity(embeddings[indexes])
    remaining = set(range(len(indexes)))
    groups: list[list[int]] = []
    while remaining:
        stack = [remaining.pop()]
        local_group: list[int] = []
        while stack:
            local = stack.pop()
            local_group.append(local)
            compatible = [candidate for candidate in list(remaining) if sims[local, candidate] >= threshold]
            for candidate in compatible:
                remaining.remove(candidate)
                stack.append(candidate)
        groups.append([indexes[local] for local in local_group])
    return groups


def _merge_entity_group(entities: list[ExtractedEntity], entity_type: str) -> ResolvedEntity:
    names = [entity.name.strip() for entity in entities if entity.name.strip()]
    aliases = sorted(
        {
            alias.strip()
            for entity in entities
            for alias in [entity.name, *entity.aliases]
            if alias and alias.strip()
        },
        key=str.lower,
    )
    canonical = sorted(names, key=lambda n: (len(n), n.lower()))[0]
    source_pdfs = sorted({pdf for entity in entities for pdf in entity.source_pdfs if pdf})
    evidence_quotes = sorted({quote for entity in entities for quote in entity.evidence_quotes if quote})
    return ResolvedEntity(
        canonical_name=canonical,
        type=entity_type,
        aliases=aliases,
        member_names=sorted(set(names), key=str.lower),
        source_pdfs=source_pdfs,
        evidence_quotes=evidence_quotes,
    )


def _add_aliases(alias_to_canonical: dict[str, str], entity: ResolvedEntity) -> None:
    for alias in [entity.canonical_name, *entity.aliases, *entity.member_names]:
        alias_to_canonical[normalize_name(alias)] = entity.canonical_name
