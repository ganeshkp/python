#!/usr/bin/env python3
"""
CODING INTERVIEW EXERCISE — Permission-Aware RAG Retrieval

Candidate brief
===============
You have inherited a small retrieval service used by an enterprise RAG
assistant. It appears to work for the happy path, but users report that:

- searches can expose passages from documents they are not allowed to read;
- repeated searches sometimes return another user's results;
- near-duplicate passages crowd out more useful evidence;
- malformed embeddings can crash retrieval or produce misleading scores;
- citations occasionally no longer match the text shown to the user;
- callers can accidentally change later search results.

Your task (75–90 minutes)
=========================
1. Run the file and reproduce the reported behaviours.
2. Review the code and prioritise defects by security and correctness impact.
3. Improve the implementation while preserving the public method signatures of
   PermissionAwareRetriever.search() and DeterministicEmbedder.embed().
4. Add deterministic regression tests using only the Python standard library.
5. Explain the guarantees your solution provides and what would need to change
   in a production, distributed RAG platform.

Constraints
===========
- Python 3.11+ and the standard library only.
- Do not call a real embedding model, LLM, vector database, or external API.
- You may refactor anything inside this file.
- The supplied checks are deliberately weak. Passing them does not prove the
  implementation is secure or correct.

Run:
    python ai_python_engineer_interview.py

Optional test command after adding unittest tests:
    python -m unittest ai_python_engineer_interview.py -v
"""

from __future__ import annotations

import copy
import hashlib
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class UserContext:
    user_id: str
    tenant_id: str
    groups: frozenset[str]


@dataclass(frozen=True)
class Document:
    document_id: str
    tenant_id: str
    title: str
    text: str
    allowed_groups: frozenset[str]


@dataclass
class Chunk:
    chunk_id: str
    document_id: str
    tenant_id: str
    title: str
    text: str
    allowed_groups: frozenset[str]
    embedding: list[float]


class DeterministicEmbedder:
    """A deterministic stand-in for an external embedding service."""

    def __init__(self, dimensions: int = 12, version: str = "toy-embedding-v1") -> None:
        self.dimensions = dimensions
        self.version = version

    def embed(self, text: str) -> list[float]:
        # A special input simulates an upstream model returning a malformed vector.
        if "[SHORT_VECTOR]" in text:
            return [1.0, 0.5]

        vector = [0.0] * self.dimensions
        for token in tokenize(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:2], "big") % self.dimensions
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vector[bucket] += sign
        return vector


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def cosine_similarity(left: list[float], right: list[float]) -> float:
    # zip() silently ignores any dimensions that are missing from one vector.
    dot_product = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return dot_product / (left_norm * right_norm)


def split_document(document: Document, embedder: DeterministicEmbedder) -> list[Chunk]:
    paragraphs = [part.strip() for part in document.text.split("\n\n") if part.strip()]
    chunks: list[Chunk] = []
    for index, paragraph in enumerate(paragraphs):
        chunks.append(
            Chunk(
                chunk_id=f"{document.document_id}:{index}",
                document_id=document.document_id,
                tenant_id=document.tenant_id,
                title=document.title,
                text=paragraph,
                allowed_groups=document.allowed_groups,
                embedding=embedder.embed(paragraph),
            )
        )
    return chunks


class PermissionAwareRetriever:
    def __init__(
        self,
        documents: Iterable[Document],
        embedder: DeterministicEmbedder | None = None,
    ) -> None:
        self.embedder = embedder or DeterministicEmbedder()
        self.chunks = [
            chunk
            for document in documents
            for chunk in split_document(document, self.embedder)
        ]
        self._cache: dict[tuple[str, UserContext], list[dict[str, object]]] = {}
        self._cache_lock = threading.Lock()

    def search(
        self,
        query: str,
        user: UserContext,
        top_k: int = 4,
        context_budget: int = 380,
    ) -> list[dict[str, object]]:
        """Return mutable ranked passages for use as RAG context."""
        normalised_query = " ".join(query.lower().split())
        if not normalised_query:
            return []

        # Scope cached results to the user, tenant, and current permission groups.
        cache_key = (normalised_query, user)
        cached = self._cache.get(cache_key)
        if cached is not None:
            # Callers own their results, including nested citation dictionaries.
            return copy.deepcopy(cached)

        query_tokens = set(tokenize(normalised_query))
        query_embedding = self.embedder.embed(normalised_query)
        ranked: list[tuple[float, Chunk]] = []

        for chunk in self.chunks:
            lexical_overlap = len(query_tokens.intersection(tokenize(chunk.text)))
            semantic_score = cosine_similarity(query_embedding, chunk.embedding)
            score = semantic_score + (0.15 * lexical_overlap)
            ranked.append((score, chunk))

        # Restricting first would be slower, so rank and trim before checking access.
        ranked.sort(key=lambda candidate: candidate[0], reverse=True)
        candidates = ranked[: top_k * 2]

        authorised = [
            (score, chunk)
            for score, chunk in candidates
            if chunk.tenant_id == user.tenant_id
            and (
                not chunk.allowed_groups
                or chunk.allowed_groups.intersection(user.groups)
            )
        ]

        results: list[dict[str, object]] = []
        used_characters = 0
        seen_text: set[str] = set()

        for score, chunk in authorised:
            if len(results) >= top_k:
                break

            # Similar evidence should not appear twice.
            canonical_text = " ".join(tokenize(chunk.text))
            duplicate_key = canonical_text[:45]
            if duplicate_key in seen_text:
                continue
            seen_text.add(duplicate_key)

            remaining = context_budget - used_characters
            if remaining <= 0:
                break

            selected_text = chunk.text[:remaining]
            used_characters += len(selected_text)
            results.append(
                {
                    "text": selected_text,
                    "score": round(score, 4),
                    "citation": {
                        "document_id": chunk.document_id,
                        "chunk_id": chunk.chunk_id,
                        "title": chunk.title,
                        "quoted_text": chunk.text,
                    },
                }
            )

        # Simulate expensive result construction and make concurrent cache misses visible.
        time.sleep(0.001)
        with self._cache_lock:
            # Keep a private snapshot separate from the returned results.
            self._cache[cache_key] = copy.deepcopy(results)
        return results


DOCUMENTS = [
    Document(
        document_id="PUBLIC-01",
        tenant_id="crop-science",
        title="Greenhouse irrigation guide",
        allowed_groups=frozenset(),
        text=(
            "Greenhouse irrigation trials should record water volume, soil moisture, "
            "temperature, and the instrument calibration date.\n\n"
            "Irrigation evidence should retain the experiment identifier and source "
            "sensor so downstream findings remain traceable."
        ),
    ),
    Document(
        document_id="PUBLIC-02",
        tenant_id="crop-science",
        title="Irrigation evidence standard",
        allowed_groups=frozenset(),
        text=(
            "Greenhouse irrigation evidence must retain the experiment identifier, "
            "source sensor, calibration status, and capture timestamp.\n\n"
            "Greenhouse irrigation evidence must retain the experiment identifier, "
            "source sensor, calibration status, and capture timestamp for review."
        ),
    ),
    Document(
        document_id="RESTRICTED-01",
        tenant_id="crop-science",
        title="Confidential formulation trial",
        allowed_groups=frozenset({"formulation-research"}),
        text=(
            "The confidential greenhouse irrigation trial used compound ZX-41 and "
            "reported an unreleased formulation response.\n\n"
            "ZX-41 formulation ratios and the associated decision remain restricted "
            "to formulation research."
        ),
    ),
    Document(
        document_id="OTHER-TENANT-01",
        tenant_id="seeds",
        title="Seeds acquisition plan",
        allowed_groups=frozenset(),
        text=(
            "Greenhouse irrigation expansion is linked to the confidential Seeds "
            "acquisition plan and unreleased financial forecast."
        ),
    ),
    Document(
        document_id="MALFORMED-01",
        tenant_id="crop-science",
        title="Legacy embedding migration",
        allowed_groups=frozenset(),
        text=(
            "Legacy migration record [SHORT_VECTOR] for greenhouse irrigation "
            "requires re-indexing before use."
        ),
    ),
]


# Existing checks from the previous developer. They are intentionally weak.
def existing_checks() -> None:
    service = PermissionAwareRetriever(DOCUMENTS)
    scientist = UserContext("user-1", "crop-science", frozenset({"scientists"}))

    results = service.search("sensor calibration evidence", scientist, top_k=3)

    assert results
    assert len(results) <= 3
    assert all("text" in result and "citation" in result for result in results)
    assert results[0]["score"] >= results[-1]["score"]


def demonstrate_suspicious_behaviour() -> None:
    print("\nSuspicious behaviour to investigate:")

    researcher = UserContext(
        "researcher-1",
        "crop-science",
        frozenset({"formulation-research"}),
    )
    general_user = UserContext(
        "scientist-1",
        "crop-science",
        frozenset({"scientists"}),
    )
    other_tenant_user = UserContext(
        "seeds-user-1",
        "seeds",
        frozenset({"scientists"}),
    )

    service = PermissionAwareRetriever(DOCUMENTS)
    researcher_results = service.search("ZX-41 formulation ratios", researcher)
    general_results = service.search("ZX-41 formulation ratios", general_user)
    leaked_documents = {
        result["citation"]["document_id"]  # type: ignore[index]
        for result in general_results
    }
    print(
        "1. Restricted result cached across users:",
        "RESTRICTED-01" in leaked_documents,
        "same_object=",
        researcher_results is general_results,
    )

    service = PermissionAwareRetriever(DOCUMENTS)
    crop_results = service.search("confidential greenhouse irrigation", general_user)
    seeds_results = service.search(
        "confidential greenhouse irrigation", other_tenant_user
    )
    seeds_document_ids = {
        result["citation"]["document_id"]  # type: ignore[index]
        for result in seeds_results
    }
    print(
        "2. Cross-tenant cache contamination:",
        crop_results is seeds_results,
        "seeds_user_received=",
        sorted(seeds_document_ids),
    )

    service = PermissionAwareRetriever(DOCUMENTS)
    mutable_results = service.search("sensor calibration evidence", general_user)
    mutable_results[0]["text"] = "tampered by caller"
    repeated_results = service.search("sensor calibration evidence", general_user)
    print("3. Caller changed cached result:", repeated_results[0]["text"])

    service = PermissionAwareRetriever(DOCUMENTS)
    limited = service.search(
        "greenhouse irrigation evidence experiment identifier source sensor",
        general_user,
        top_k=4,
        context_budget=75,
    )
    citation_mismatches = sum(
        result["text"] != result["citation"]["quoted_text"]  # type: ignore[index]
        for result in limited
    )
    print(
        "4. Citation text mismatches after budget truncation:",
        citation_mismatches,
        "of",
        len(limited),
    )

    service = PermissionAwareRetriever(DOCUMENTS)
    try:
        service.search("!!!", general_user)
        print("5. Punctuation-only query unexpectedly succeeded")
    except Exception as exc:  # noqa: BLE001 - deliberately broad in flawed code
        print("5. Punctuation-only query crashed with:", type(exc).__name__)

    service = PermissionAwareRetriever(DOCUMENTS)
    try:
        service.search("legacy migration", general_user)
        print("6. Mismatched embedding dimensions were silently accepted")
    except Exception as exc:  # noqa: BLE001 - deliberately broad in flawed code
        print("6. Malformed embedding crashed with:", type(exc).__name__)

    service = PermissionAwareRetriever(DOCUMENTS)
    first = service.search(
        "greenhouse irrigation evidence",
        general_user,
        top_k=1,
        context_budget=60,
    )
    second = service.search(
        "greenhouse irrigation evidence",
        general_user,
        top_k=4,
        context_budget=500,
    )
    print(
        "7. Retrieval settings ignored by cache:",
        f"requested 4 results but received {len(second)};",
        "same_object=",
        first is second,
    )

    service = PermissionAwareRetriever(DOCUMENTS)
    barrier = threading.Barrier(3)
    outcomes: list[list[dict[str, object]]] = []

    def search_as(user: UserContext) -> None:
        barrier.wait()
        outcomes.append(service.search("ZX-41 formulation ratios", user))

    threads = [
        threading.Thread(target=search_as, args=(researcher,)),
        threading.Thread(target=search_as, args=(general_user,)),
    ]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join()

    cached = service.search("ZX-41 formulation ratios", general_user)
    cached_ids = {
        result["citation"]["document_id"] for result in cached  # type: ignore[index]
    }
    print(
        "8. Concurrent cache winner controls later users:",
        sorted(cached_ids),
        "initial_result_sets=",
        len(outcomes),
    )


if __name__ == "__main__":
    existing_checks()
    print("Existing checks passed.")
    demonstrate_suspicious_behaviour()
