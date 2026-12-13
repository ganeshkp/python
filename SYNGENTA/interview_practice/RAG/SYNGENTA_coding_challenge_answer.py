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
    python SYNGENTA/SYNGENTA_coding_challenge_answer.py

Optional test command after adding unittest tests:
    python -m unittest SYNGENTA.test_retriever_cache_unittest -v
"""

"""
I compared [the original file](/root/projects/python/SYNGENTA/SYNGENTA_coding_challenge_original.py) with [the updated answer](/root/projects/python/SYNGENTA/SYNGENTA_coding_challenge_answer.py). The eight reported problems are addressed, though several share the same root cause.

Issue	Root cause in the original	Fix and why it works
1. Restricted results cached across users	The cache key contained only the query. A cache hit returned immediately, bypassing permission filtering. A general user could therefore receive results generated for a researcher.	The key now includes the full UserContext: user ID, tenant ID, and groups. Different permission contexts use separate cache entries. Changed group membership also produces a different key.

2. Cross-tenant contamination	Tenant identity was absent from the cache key. Tenant filtering applied during a fresh search, but not when returning another tenant’s cached results.	Including UserContext separates tenants even when their user IDs, groups, and queries match. Tenant filtering also runs before scoring documents on a cache miss.

3. Caller changed cached results	The cache stored the same mutable list that search() returned. Cache hits also returned that list directly. Editing a passage or nested citation therefore edited the cache itself.	Results are deep-copied when stored and on cache hits. Each caller receives independently mutable data, including nested citation dictionaries.

4. Citation mismatch after truncation	The displayed text used chunk.text[:remaining], but citation["quoted_text"] used the complete chunk.text.	Both now use selected_text, so the quote exactly matches the passage actually returned within the budget.

5. Punctuation-only query crashed	"!!!" passed the nonempty-string check but produced no tokens and an all-zero embedding. Cosine similarity divided by a zero norm.	search() checks for tokens before embedding and returns [] for tokenless queries. It also returns [] for zero query vectors. Independently, cosine similarity handles zero vectors without division by zero.

6. Mismatched embedding dimensions accepted	zip(left, right) silently stopped at the shorter vector. The dot product used only overlapping dimensions while the norms used complete vectors, producing an invalid score.	Embeddings are validated against the configured dimension before scoring. Invalid document vectors are skipped; malformed query vectors raise ValueError. Direct calls to cosine similarity also reject dimension mismatches.

7. Retrieval settings ignored	top_k and context_budget were absent from the cache key. A later request inherited the first request’s count and truncation.	Both settings are included in the key, so each combination gets its own results.

8. Concurrent cache winner controlled later users	Concurrent searches for different users wrote to the same query-only entry. Whichever write finished last determined subsequent results. The write lock serialized writes but did not separate users.	User-specific keys prevent those searches from overwriting each other’s entries. Cache reads and writes use the lock, and deep copies prevent shared-result mutation.

The correct cache key is the main fix for issues 1, 2, 7, and 8. A lock alone would still allow the wrong user’s results to be retrieved.

There are also additional corrections beyond those eight symptoms:

- Permission filtering happens before ranking. Originally, all chunks were ranked and only the first top_k * 2 were considered for permission filtering. High-scoring restricted documents could fill those slots, leaving few or no readable results even when readable documents existed. The updated code filters access first and considers all remaining valid candidates. This fixes missing results; the original cache-miss path did already filter returned documents.

- Cosine similarity is numerically safer. The [updated function (line 120)](/root/projects/python/SYNGENTA/SYNGENTA_coding_challenge_answer.py:120) rejects nonnumeric and nonfinite values, scales vectors before normalization to avoid overflow, and bounds the cosine result to [-1, 1].

- Configuration and limits are validated. Embedding dimensions must be positive integers. Search limits must be nonnegative integers; zero limits return []. This avoids accidental negative slicing and unclear failures from invalid values.

- The malformed-vector simulation is case-insensitive. Search lowercases queries, so the original uppercase-only [SHORT_VECTOR] check could miss the marker in query input. The simulation now works after normalization too.
The demonstration changes serve a different purpose: they report the corrected behavior. For example, returning [] for "!!!" is now expected, so printing “unexpectedly succeeded” would be misleading. Removing the artificial sleep() does not fix concurrency; the cache isolation does.

Two limits remain visible in the comparison:
- Near-duplicate detection is unchanged: it still compares the first 45 characters of normalized text. Different passages sharing that prefix may be incorrectly merged.
- Cache invalidation for changes to indexed documents or their permissions is not implemented. Updated user groups create a new key, but editing a chunk’s permissions after results are cached does not invalidate that entry.

Matching regression coverage exists in the [unittest file](/root/projects/python/SYNGENTA/test_retriever_cache_unittest.py) and [pytest file](/root/projects/python/SYNGENTA/test_retriever_cache_pytest.py), including forced concurrent cache misses. The last verification passed 16 unittest tests, including subtests, and 42 pytest cases.

"""

from __future__ import annotations

import copy
import hashlib
import math
import re
import threading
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
        if type(dimensions) is not int or dimensions <= 0:
            raise ValueError("dimensions must be a positive integer")
        self.dimensions = dimensions
        self.version = version

    def embed(self, text: str) -> list[float]:
        # A special input simulates an upstream model returning a malformed vector.
        if "[short_vector]" in text.lower():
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


def validate_embedding(vector: list[float], dimensions: int) -> None:
    """Reject empty, mismatched, nonnumeric, or nonfinite embeddings."""
    if not vector or len(vector) != dimensions:
        raise ValueError("embedding dimensions do not match")
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        for value in vector
    ):
        raise ValueError("embedding values must be finite numbers")


def cosine_similarity(left: list[float], right: list[float]) -> float:
    """Compare valid vectors; zero vectors have no semantic similarity."""
    validate_embedding(left, len(right))
    validate_embedding(right, len(left))
    left_scale = max(abs(value) for value in left)
    right_scale = max(abs(value) for value in right)
    if left_scale == 0 or right_scale == 0:
        return 0.0
    # Scale before normalization to avoid overflowing on large finite values.
    left_unit = [value / left_scale for value in left]
    right_unit = [value / right_scale for value in right]
    left_norm = math.hypot(*left_unit)
    right_norm = math.hypot(*right_unit)
    score = sum(
        (a / left_norm) * (b / right_norm) for a, b in zip(left_unit, right_unit)
    )
    return max(-1.0, min(1.0, score))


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
        self._cache: dict[
            tuple[str, UserContext, int, int], list[dict[str, object]]
        ] = {}
        self._cache_lock = threading.Lock()

    def search(
        self,
        query: str,
        user: UserContext,
        top_k: int = 4,
        context_budget: int = 380,
    ) -> list[dict[str, object]]:
        """Return independent passages; reject invalid limits/query vectors.

        Empty, punctuation-only, and zero-vector queries return no results.
        Invalid document vectors are excluded, leaving valid evidence available.
        """
        for name, value in (("top_k", top_k), ("context_budget", context_budget)):
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        normalised_query = " ".join(query.lower().split())
        query_tokens = set(tokenize(normalised_query))
        if not query_tokens or top_k == 0 or context_budget == 0:
            return []

        # All request inputs that affect results belong in the cache key.
        cache_key = (normalised_query, user, top_k, context_budget)
        with self._cache_lock:
            cached = self._cache.get(cache_key)
        if cached is not None:
            # Callers own their results, including nested citation dictionaries.
            return copy.deepcopy(cached)

        query_embedding = self.embedder.embed(normalised_query)
        validate_embedding(query_embedding, self.embedder.dimensions)
        if not any(query_embedding):
            return []
        ranked: list[tuple[float, Chunk]] = []

        for chunk in self.chunks:
            # Unreadable passages must not compete with accessible evidence.
            if chunk.tenant_id != user.tenant_id or (
                chunk.allowed_groups
                and not chunk.allowed_groups.intersection(user.groups)
            ):
                continue
            try:
                validate_embedding(chunk.embedding, self.embedder.dimensions)
            except ValueError:
                continue
            if not any(chunk.embedding):
                continue
            lexical_overlap = len(query_tokens.intersection(tokenize(chunk.text)))
            semantic_score = cosine_similarity(query_embedding, chunk.embedding)
            score = semantic_score + (0.15 * lexical_overlap)
            ranked.append((score, chunk))

        ranked.sort(key=lambda candidate: candidate[0], reverse=True)

        results: list[dict[str, object]] = []
        used_characters = 0
        seen_text: set[str] = set()

        for score, chunk in ranked:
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
                        "quoted_text": selected_text,
                    },
                }
            )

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
    print("\nRegression demonstrations:")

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
    print(
        "3. Caller changed cached result:",
        repeated_results[0]["text"] == "tampered by caller",
    )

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
    print("5. Punctuation-only query returns:", service.search("!!!", general_user))

    service = PermissionAwareRetriever(DOCUMENTS)
    valid_results = service.search("legacy migration", general_user)
    print(
        "6. Malformed embedding included in results:",
        any(
            result["citation"]["document_id"] == "MALFORMED-01"
            for result in valid_results
        ),
    )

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
    expected = PermissionAwareRetriever(DOCUMENTS).search(
        "greenhouse irrigation evidence", general_user, top_k=4, context_budget=500
    )
    print(
        "7. Retrieval settings ignored by cache:",
        second != expected,
        f"returned {len(second)} passages (top_k is an upper limit);",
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
        "RESTRICTED-01" in cached_ids,
        "general_user_received=",
        sorted(cached_ids),
        "initial_result_sets=",
        len(outcomes),
    )


if __name__ == "__main__":
    existing_checks()
    print("Existing checks passed.")
    demonstrate_suspicious_behaviour()
