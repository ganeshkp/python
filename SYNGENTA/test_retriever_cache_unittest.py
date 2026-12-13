import unittest

from SYNGENTA.SYNGENTA_coding_challenge_answer import (
    DOCUMENTS,
    PermissionAwareRetriever,
    UserContext,
)


class UserScopedCacheTests(unittest.TestCase):
    query = "ZX-41 formulation ratios"

    def test_restricted_results_are_not_shared_between_users(self):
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
                self.assertIsNot(results[researcher.user_id], results[general_user.user_id])
                self.assertIn(
                    "RESTRICTED-01",
                    {r["citation"]["document_id"] for r in results[researcher.user_id]},
                )
                for _ in range(2):
                    self.assertNotIn(
                        "RESTRICTED-01",
                        {
                            r["citation"]["document_id"]
                            for r in service.search(self.query, general_user)
                        },
                    )

    def test_changed_groups_do_not_reuse_privileged_results(self):
        service = PermissionAwareRetriever(DOCUMENTS)
        researcher = UserContext(
            "user-1", "crop-science", frozenset({"formulation-research"})
        )
        service.search(self.query, researcher)
        revoked_user = UserContext("user-1", "crop-science", frozenset())
        results = service.search(self.query, revoked_user)
        self.assertNotIn(
            "RESTRICTED-01", {r["citation"]["document_id"] for r in results}
        )

    def test_users_with_same_groups_receive_separate_results(self):
        service = PermissionAwareRetriever(DOCUMENTS)
        first_user = UserContext("user-1", "crop-science", frozenset())
        second_user = UserContext("user-2", "crop-science", frozenset())
        first_results = service.search(self.query, first_user)
        second_results = service.search(self.query, second_user)
        self.assertTrue(first_results)
        self.assertEqual(first_results, second_results)
        self.assertIsNot(first_results, second_results)
        first_results[0]["citation"]["title"] = "changed by first user"
        self.assertNotEqual(first_results, service.search(self.query, second_user))


if __name__ == "__main__":
    unittest.main()
