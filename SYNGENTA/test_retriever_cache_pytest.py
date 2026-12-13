import copy

import pytest

from SYNGENTA.SYNGENTA_coding_challenge_answer import (
    DOCUMENTS,
    PermissionAwareRetriever,
    UserContext,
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
    users = (
        (researcher, general_user)
        if researcher_first
        else (general_user, researcher)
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
    privileged_results = service.search(QUERY, researcher)
    assert "RESTRICTED-01" in document_ids(privileged_results)

    revoked_user = UserContext(researcher.user_id, researcher.tenant_id, frozenset())
    results = service.search(QUERY, revoked_user)

    assert "RESTRICTED-01" not in document_ids(results)
    assert results is not privileged_results


def test_users_with_same_groups_receive_separate_results(service, general_user):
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
