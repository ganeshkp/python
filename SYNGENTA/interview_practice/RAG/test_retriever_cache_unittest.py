import copy
import math
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from SYNGENTA.interview_practice.RAG.SYNGENTA_coding_challenge_answer import (
    DOCUMENTS,
    Document,
    PermissionAwareRetriever,
    UserContext,
    cosine_similarity,
)


class UserScopedCacheTests(unittest.TestCase):
    query = "ZX-41 formulation ratios"

    def test_restricted_results_are_not_shared_between_users(self):
        """Keep restricted results private in both search orders and on cache hits."""
        researcher = UserContext(
            "researcher-1", "crop-science", frozenset({"formulation-research"})
        )
        general_user = UserContext(
            "scientist-1", "crop-science", frozenset({"scientists"})
        )
        for users in ((researcher, general_user), (general_user, researcher)):
            with self.subTest(first_user=users[0].user_id):
                service = PermissionAwareRetriever(DOCUMENTS)
                results = {
                    user.user_id: service.search(self.query, user) for user in users
                }
                self.assertIsNot(
                    results[researcher.user_id], results[general_user.user_id]
                )
                self.assertIn(
                    "RESTRICTED-01",
                    {r["citation"]["document_id"] for r in results[researcher.user_id]},
                )
                self.assertNotIn(
                    "RESTRICTED-01",
                    {
                        r["citation"]["document_id"]
                        for r in results[general_user.user_id]
                    },
                )
                for user in users:
                    self.assertEqual(
                        service.search(self.query, user), results[user.user_id]
                    )

    def test_changed_groups_do_not_reuse_privileged_results(self):
        """Stop returning restricted cached passages after a user's groups change."""
        service = PermissionAwareRetriever(DOCUMENTS)
        researcher = UserContext(
            "user-1", "crop-science", frozenset({"formulation-research"})
        )
        privileged_results = service.search(self.query, researcher)
        self.assertIn(
            "RESTRICTED-01", {r["citation"]["document_id"] for r in privileged_results}
        )
        revoked_user = UserContext("user-1", "crop-science", frozenset())
        results = service.search(self.query, revoked_user)
        self.assertNotIn(
            "RESTRICTED-01", {r["citation"]["document_id"] for r in results}
        )
        self.assertIsNot(results, privileged_results)

    def test_users_with_same_groups_receive_separate_results(self):
        """Isolate mutable results even when two users have identical permissions."""
        service = PermissionAwareRetriever(DOCUMENTS)
        first_user = UserContext("user-1", "crop-science", frozenset())
        second_user = UserContext("user-2", "crop-science", frozenset())
        first_results = service.search(self.query, first_user)
        second_results = service.search(self.query, second_user)
        self.assertTrue(first_results)
        self.assertEqual(first_results, second_results)
        self.assertIsNot(first_results, second_results)
        original_title = second_results[0]["citation"]["title"]
        first_results[0]["citation"]["title"] = "changed by first user"
        repeated_results = service.search(self.query, second_user)
        self.assertEqual(repeated_results[0]["citation"]["title"], original_title)

    def test_caller_mutations_do_not_change_cached_results(self):
        """Protect cached data from text, citation, and list edits on misses and hits."""
        query = "sensor calibration evidence"
        general_user = UserContext(
            "scientist-1", "crop-science", frozenset({"scientists"})
        )
        for cache_hit in (False, True):
            for mutation in ("text", "citation", "clear", "append"):
                with self.subTest(cache_hit=cache_hit, mutation=mutation):
                    service = PermissionAwareRetriever(DOCUMENTS)
                    if cache_hit:
                        service.search(query, general_user)

                    results = service.search(query, general_user)
                    self.assertTrue(results)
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
                    self.assertEqual(repeated_results, expected)
                    self.assertIsNot(repeated_results, results)


class RetrievalRegressionTests(unittest.TestCase):
    def setUp(self):
        self.service = PermissionAwareRetriever(DOCUMENTS)
        self.user = UserContext(
            "scientist-1", "crop-science", frozenset({"scientists"})
        )

    def test_cache_isolated_between_tenants(self):
        """Keep tenant data separate even when user IDs and groups are identical."""
        for first_tenant in ("crop-science", "seeds"):
            with self.subTest(first_tenant=first_tenant):
                service = PermissionAwareRetriever(DOCUMENTS)
                tenants = [
                    first_tenant,
                    "seeds" if first_tenant == "crop-science" else "crop-science",
                ]
                for tenant in tenants * 2:
                    user = UserContext("shared-id", tenant, frozenset())
                    results = service.search("confidential greenhouse irrigation", user)
                    ids = {r["citation"]["document_id"] for r in results}
                    allowed = {
                        doc.document_id for doc in DOCUMENTS if doc.tenant_id == tenant
                    }
                    self.assertTrue(results)
                    self.assertLessEqual(ids, allowed)
                    if tenant == "seeds":
                        self.assertEqual(ids, {"OTHER-TENANT-01"})

    def test_citations_match_truncated_passages(self):
        """Keep quotes identical to displayed passages and obey the total text budget."""
        for budget in (1, 75, 200):
            with self.subTest(budget=budget):
                results = self.service.search(
                    "sensor calibration evidence", self.user, context_budget=budget
                )
                self.assertTrue(results)
                self.assertEqual(sum(len(r["text"]) for r in results), budget)
                originals = {
                    chunk.chunk_id: chunk.text for chunk in self.service.chunks
                }
                for result in results:
                    self.assertEqual(result["text"], result["citation"]["quoted_text"])
                    self.assertTrue(
                        originals[result["citation"]["chunk_id"]].startswith(
                            result["text"]
                        )
                    )
                self.assertEqual(
                    self.service.search(
                        "sensor calibration evidence", self.user, context_budget=budget
                    ),
                    results,
                )

    def test_empty_queries_return_no_results(self):
        """Return an empty list for tokenless queries without invoking the embedder."""
        for query in ("", "  \t\n", "!!!", " ... ?! "):
            with self.subTest(query=query):
                with patch.object(
                    self.service.embedder,
                    "embed",
                    side_effect=AssertionError("unexpected embedding"),
                ):
                    self.assertEqual(self.service.search(query, self.user), [])

    def test_bad_document_vectors_are_excluded(self):
        """Skip invalid or zero document vectors while still returning valid evidence."""
        vectors = [[1.0, 0.5], [float("nan")] * 12, [float("inf")] * 12, [0.0] * 12]
        for vector in vectors:
            with self.subTest(vector=vector):
                service = PermissionAwareRetriever(DOCUMENTS)
                service.chunks[0].embedding = vector
                results = service.search("greenhouse irrigation", self.user)
                self.assertTrue(results)
                self.assertNotIn(
                    service.chunks[0].chunk_id,
                    {r["citation"]["chunk_id"] for r in results},
                )
                self.assertNotIn(
                    "MALFORMED-01", {r["citation"]["document_id"] for r in results}
                )
                self.assertTrue(all(math.isfinite(r["score"]) for r in results))

    def test_invalid_query_vectors_are_rejected(self):
        """Raise a clear error for malformed query embeddings instead of scoring them."""
        for vector in ([1.0, 0.5], [float("nan")] * 12, [float("inf")] * 12):
            with self.subTest(vector=vector):
                with patch.object(self.service.embedder, "embed", return_value=vector):
                    with self.assertRaisesRegex(ValueError, "embedding"):
                        self.service.search("sensor calibration evidence", self.user)

    def test_zero_query_vector_returns_no_results(self):
        """Handle a zero query vector without dividing by zero or ranking arbitrary text."""
        with patch.object(self.service.embedder, "embed", return_value=[0.0] * 12):
            self.assertEqual(
                self.service.search("sensor calibration evidence", self.user), []
            )

    def test_cosine_similarity_validates_vectors(self):
        """Reject mismatched dimensions and handle zero and large vectors safely."""
        with self.assertRaisesRegex(ValueError, "dimensions"):
            cosine_similarity([1.0, 0.5], [1.0, 0.5, 0.2])
        self.assertEqual(cosine_similarity([0.0, 0.0], [1.0, 0.0]), 0.0)
        self.assertAlmostEqual(cosine_similarity([1e308, 1e308], [1e308, 1e308]), 1.0)

    def test_cache_respects_retrieval_settings(self):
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
        for settings in (((1, 500), (4, 500)), ((4, 10), (4, 500))):
            for order in (settings, settings[::-1]):
                with self.subTest(order=order):
                    service = PermissionAwareRetriever(documents)
                    for top_k, budget in order * 2:
                        results = service.search(
                            "evidence sensor", self.user, top_k, budget
                        )
                        expected = PermissionAwareRetriever(documents).search(
                            "evidence sensor", self.user, top_k, budget
                        )
                        self.assertEqual(results, expected)
                        self.assertEqual(len(results), 1 if budget == 10 else top_k)
                        self.assertLessEqual(
                            sum(len(r["text"]) for r in results), budget
                        )

    def test_invalid_limits_are_rejected(self):
        """Reject negative or noninteger limits before slicing or caching results."""
        for limit in ("top_k", "context_budget"):
            for value in (-1, 1.5, True):
                with self.subTest(limit=limit, value=value):
                    with self.assertRaisesRegex(ValueError, limit):
                        self.service.search(
                            "sensor evidence", self.user, **{limit: value}
                        )

    def test_zero_limits_return_no_results(self):
        """Treat a zero result count or context budget as an empty request."""
        for limit in ("top_k", "context_budget"):
            with self.subTest(limit=limit):
                self.assertEqual(
                    self.service.search("sensor evidence", self.user, **{limit: 0}), []
                )

    def test_permission_filter_precedes_ranking(self):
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
        results = PermissionAwareRetriever(documents).search(
            "sensor calibration", self.user, top_k=1
        )
        self.assertEqual({r["citation"]["document_id"] for r in results}, {"public"})

    def test_concurrent_searches_preserve_user_permissions(self):
        """Force simultaneous cache misses and verify each user's initial and cached results."""
        query = "ZX-41 formulation ratios"
        users = [
            UserContext(
                "researcher-1", "crop-science", frozenset({"formulation-research"})
            ),
            self.user,
            UserContext("seeds-user", "seeds", frozenset()),
        ]
        barrier = Barrier(len(users))
        original_embed = self.service.embedder.embed

        def synchronized_embed(text):
            barrier.wait(timeout=5)
            return original_embed(text)

        with patch.object(
            self.service.embedder, "embed", side_effect=synchronized_embed
        ):
            with ThreadPoolExecutor(max_workers=len(users)) as pool:
                futures = [
                    pool.submit(self.service.search, query, user) for user in users
                ]
                results = [future.result(timeout=10) for future in futures]

        for user, result in zip(users, results):
            expected = PermissionAwareRetriever(DOCUMENTS).search(query, user)
            self.assertEqual(result, expected)
            self.assertEqual(self.service.search(query, user), expected)
        self.assertIn(
            "RESTRICTED-01", {r["citation"]["document_id"] for r in results[0]}
        )
        self.assertNotIn(
            "RESTRICTED-01", {r["citation"]["document_id"] for r in results[1]}
        )
        self.assertEqual(
            {r["citation"]["document_id"] for r in results[2]}, {"OTHER-TENANT-01"}
        )


if __name__ == "__main__":
    unittest.main()
