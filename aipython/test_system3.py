import pytest
from system3 import SearchService, documents, general_user, researcher


@pytest.mark.parametrize("researcher_first", [True, False])
def test_access_isolation(researcher_first):

    service = SearchService(documents)

    users = (
        (researcher, general_user) if researcher_first else (general_user, researcher)
    )

    results = {user.user_id: service.search("research", user) for user in users}

    researcher_ids = [doc.document_id for doc in results[researcher.user_id]]

    employee_ids = [doc.document_id for doc in results[general_user.user_id]]

    assert "DOC-02" in researcher_ids
    assert "DOC-02" not in employee_ids

    assert researcher_ids == ["DOC-02", "DOC-05", "DOC-01"]

    assert employee_ids == ["DOC-01", "DOC-04"]

    # Verify cache hits.
    for user in users:
        cached = service.search("research", user)

        assert cached == results[user.user_id]
        assert cached is not results[user.user_id]
