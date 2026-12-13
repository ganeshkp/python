import copy
import math
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest

from SYNGENTA.interview_practice.RAG.SYNGENTA_coding_challenge_answer import (
    DOCUMENTS,
    Document,
    PermissionAwareRetriever,
    UserContext,
    cosine_similarity,
)

QUERY = "ZX-41 formulation ratios"


@pytest.fixture
def service():
    return PermissionAwareRetriever(DOCUMENTS)


@pytest.fixture
def researcher():
    return UserContext(
        "researcher-1", "crop-science", frozenset({"formulation-research"})
    )


@pytest.fixture
def general_user():
    return UserContext("scientist-1", "crop-science", frozenset({"scientists"}))


def document_ids(results):
    return {result["citation"]["document_id"] for result in results}


@pytest.mark.parametrize("researcher_first", [True, False])
def test_restricted_results_are_not_shared_between_users(
    service, researcher, general_user, researcher_first
):
    """Keep restricted results private in both search orders and on cache hits."""
    users = (
        (researcher, general_user) if researcher_first else (general_user, researcher)
    )
    results = {user.user_id: service.search(QUERY, user) for user in users}
    researcher_results = results[researcher.user_id]
    general_results = results[general_user.user_id]

    assert "RESTRICTED-01" in document_ids(researcher_results)
    assert "RESTRICTED-01" not in document_ids(general_results)
    assert researcher_results is not general_results

    # Cache hits must preserve each user's access restrictions too.
    assert service.search(QUERY, researcher) == researcher_results
    assert service.search(QUERY, general_user) == general_results


def test_changed_groups_do_not_reuse_privileged_results(service, researcher):
    """Stop returning restricted cached passages after a user's groups change."""
    privileged_results = service.search(QUERY, researcher)
    assert "RESTRICTED-01" in document_ids(privileged_results)

    revoked_user = UserContext(researcher.user_id, researcher.tenant_id, frozenset())
    results = service.search(QUERY, revoked_user)

    assert "RESTRICTED-01" not in document_ids(results)
    assert results is not privileged_results


def test_users_with_same_groups_receive_separate_results(service, general_user):
    """Isolate mutable results even when two users have identical permissions."""
    second_user = UserContext(
        "scientist-2", general_user.tenant_id, general_user.groups
    )
    first_results = service.search(QUERY, general_user)
    second_results = service.search(QUERY, second_user)

    assert first_results
    assert first_results == second_results
    assert first_results is not second_results

    original_title = second_results[0]["citation"]["title"]
    first_results[0]["citation"]["title"] = "changed by first user"
    repeated_results = service.search(QUERY, second_user)
    assert repeated_results[0]["citation"]["title"] == original_title


@pytest.mark.parametrize("cache_hit", [False, True], ids=["cache-miss", "cache-hit"])
@pytest.mark.parametrize("mutation", ["text", "citation", "clear", "append"])
def test_caller_mutations_do_not_change_cached_results(
    service, general_user, cache_hit, mutation
):
    """Protect cached data from text, citation, and list edits on misses and hits."""
    query = "sensor calibration evidence"
    if cache_hit:
        service.search(query, general_user)

    results = service.search(query, general_user)
    assert results
    expected = copy.deepcopy(results)

    if mutation == "text":
        results[0]["text"] = "tampered by caller"
    elif mutation == "citation":
        results[0]["citation"]["quoted_text"] = "tampered citation"
    elif mutation == "clear":
        results.clear()
    else:
        results.append({"text": "injected passage"})

    repeated_results = service.search(query, general_user)
    assert repeated_results == expected
    assert repeated_results is not results


@pytest.mark.parametrize("first_tenant", ["crop-science", "seeds"])
def test_cache_isolated_between_tenants(service, first_tenant):
    """Keep tenant data separate even when user IDs and groups are identical."""
    tenants = [
        first_tenant,
        "seeds" if first_tenant == "crop-science" else "crop-science",
    ]
    for tenant in tenants * 2:
        user = UserContext("shared-id", tenant, frozenset())
        results = service.search("confidential greenhouse irrigation", user)
        allowed_ids = {doc.document_id for doc in DOCUMENTS if doc.tenant_id == tenant}
        assert results
        assert document_ids(results) <= allowed_ids
        if tenant == "seeds":
            assert document_ids(results) == {"OTHER-TENANT-01"}


@pytest.mark.parametrize("budget", [1, 75, 200])
def test_citations_match_truncated_passages(service, general_user, budget):
    """Keep quotes identical to displayed passages and obey the total text budget."""
    results = service.search(
        "sensor calibration evidence", general_user, context_budget=budget
    )
    assert results
    assert sum(len(result["text"]) for result in results) == budget
    originals = {chunk.chunk_id: chunk.text for chunk in service.chunks}
    for result in results:
        assert result["text"] == result["citation"]["quoted_text"]
        assert originals[result["citation"]["chunk_id"]].startswith(result["text"])
    assert (
        service.search(
            "sensor calibration evidence", general_user, context_budget=budget
        )
        == results
    )


@pytest.mark.parametrize("query", ["", "  \t\n", "!!!", " ... ?! "])
def test_empty_queries_return_no_results(service, general_user, query):
    """Return an empty list for tokenless queries without invoking the embedder."""
    with patch.object(
        service.embedder, "embed", side_effect=AssertionError("unexpected embedding")
    ):
        assert service.search(query, general_user) == []


@pytest.mark.parametrize(
    "vector", [[1.0, 0.5], [float("nan")] * 12, [float("inf")] * 12, [0.0] * 12]
)
def test_bad_document_vectors_are_excluded(service, general_user, vector):
    """Skip invalid or zero document vectors while still returning valid evidence."""
    service.chunks[0].embedding = vector
    results = service.search("greenhouse irrigation", general_user)
    assert results
    assert service.chunks[0].chunk_id not in {
        r["citation"]["chunk_id"] for r in results
    }
    assert "MALFORMED-01" not in document_ids(results)
    assert all(math.isfinite(result["score"]) for result in results)


@pytest.mark.parametrize(
    "vector", [[1.0, 0.5], [float("nan")] * 12, [float("inf")] * 12]
)
def test_invalid_query_vectors_are_rejected(service, general_user, vector):
    """Raise a clear error for malformed query embeddings instead of scoring them."""
    with patch.object(service.embedder, "embed", return_value=vector):
        with pytest.raises(ValueError, match="embedding"):
            service.search("sensor calibration evidence", general_user)


def test_zero_query_vector_returns_no_results(service, general_user):
    """Handle a zero query vector without dividing by zero or ranking arbitrary text."""
    with patch.object(service.embedder, "embed", return_value=[0.0] * 12):
        assert service.search("sensor calibration evidence", general_user) == []


def test_cosine_similarity_validates_vectors():
    """Reject mismatched dimensions and handle zero and large vectors safely."""
    with pytest.raises(ValueError, match="dimensions"):
        cosine_similarity([1.0, 0.5], [1.0, 0.5, 0.2])
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert cosine_similarity([1e308, 1e308], [1e308, 1e308]) == pytest.approx(1.0)


@pytest.mark.parametrize("settings", [((1, 500), (4, 500)), ((4, 10), (4, 500))])
def test_cache_respects_retrieval_settings(general_user, settings):
    """Vary result count and text budget independently without reusing stale results."""
    documents = [
        Document(
            str(i),
            "crop-science",
            str(i),
            f"Evidence {i} describes sensor calibration.",
            frozenset(),
        )
        for i in range(4)
    ]
    for order in (settings, settings[::-1]):
        service = PermissionAwareRetriever(documents)
        for top_k, budget in order * 2:
            results = service.search("evidence sensor", general_user, top_k, budget)
            expected = PermissionAwareRetriever(documents).search(
                "evidence sensor", general_user, top_k, budget
            )
            assert results == expected
            assert len(results) == (1 if budget == 10 else top_k)
            assert sum(len(r["text"]) for r in results) <= budget


@pytest.mark.parametrize("limit", ["top_k", "context_budget"])
@pytest.mark.parametrize("value", [-1, 1.5, True])
def test_invalid_limits_are_rejected(service, general_user, limit, value):
    """Reject negative or noninteger limits before slicing or caching results."""
    with pytest.raises(ValueError, match=limit):
        service.search(QUERY, general_user, **{limit: value})


@pytest.mark.parametrize("limit", ["top_k", "context_budget"])
def test_zero_limits_return_no_results(service, general_user, limit):
    """Treat a zero result count or context budget as an empty request."""
    assert service.search(QUERY, general_user, **{limit: 0}) == []


def test_permission_filter_precedes_ranking(general_user):
    """Prevent high-scoring restricted documents from crowding out readable evidence."""
    documents = [
        Document(
            str(i),
            "crop-science",
            "Secret",
            "sensor calibration",
            frozenset({"private"}),
        )
        for i in range(5)
    ]
    documents.append(
        Document("public", "crop-science", "Public", "sensor evidence", frozenset())
    )
    service = PermissionAwareRetriever(documents)
    assert document_ids(
        service.search("sensor calibration", general_user, top_k=1)
    ) == {"public"}


def test_concurrent_searches_preserve_user_permissions(
    service, researcher, general_user
):
    """Force simultaneous cache misses and verify each user's initial and cached results."""
    users = [researcher, general_user, UserContext("seeds-user", "seeds", frozenset())]
    barrier = Barrier(len(users))
    original_embed = service.embedder.embed

    def synchronized_embed(text):
        barrier.wait(timeout=5)
        return original_embed(text)

    with patch.object(service.embedder, "embed", side_effect=synchronized_embed):
        with ThreadPoolExecutor(max_workers=len(users)) as pool:
            futures = [pool.submit(service.search, QUERY, user) for user in users]
            results = [future.result(timeout=10) for future in futures]

    for user, result in zip(users, results):
        expected = PermissionAwareRetriever(DOCUMENTS).search(QUERY, user)
        assert result == expected
        assert service.search(QUERY, user) == expected
    assert "RESTRICTED-01" in document_ids(results[0])
    assert "RESTRICTED-01" not in document_ids(results[1])
    assert document_ids(results[2]) == {"OTHER-TENANT-01"}
