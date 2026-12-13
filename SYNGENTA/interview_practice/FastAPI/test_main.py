import pytest
from fastapi.testclient import TestClient

from SYNGENTA.interview_practice.FastAPI.main import app, documents

client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_data():
    documents.clear()

    # Resets document id between tests
    import SYNGENTA.interview_practice.FastAPI.main as main

    main.next_id = 1

    yield

    documents.clear()


# TEST1
def test_create_document():
    response = client.post(
        "/documents", json={"title": "Python Guide", "content": "Learning FastAPI"}
    )

    assert response.status_code == 201
    assert response.json()["id"] == 1
    assert documents[1] == {
        "title": "Python Guide",
        "content": "Learning FastAPI",
        "owner_id": 101,
    }


def test_create_multiple_documents():
    payloads = [
        {"title": "Python Guide", "content": "Learning FastAPI"},
        {"title": "Testing Guide", "content": "Learning pytest"},
    ]

    for expected_id, payload in enumerate(payloads, start=1):
        response = client.post("/documents", json=payload)

        assert response.status_code == 201
        assert response.json() == {"id": expected_id}

    assert len(documents) == 2
    for doc_id, payload in enumerate(payloads, start=1):
        response = client.get(f"/documents/{doc_id}")

        assert response.status_code == 200
        assert response.json() == {**payload, "owner_id": 101}


# Test 2: Validate invalid input
def test_invalid_document():
    response = client.post("/documents", json={"title": "Hi", "content": "Test"})

    assert response.status_code == 422


# Test 3: Retrieve an existing document
def test_get_document():
    client.post("/documents", json={"title": "Python Guide", "content": "Testing"})

    response = client.get("/documents/1")

    assert response.status_code == 200
    assert response.json()["title"] == "Python Guide"


# Test 4: Retrieve a missing document
def test_document_not_found():
    response = client.get("/documents/999")

    assert response.status_code == 404
