"""
Implement a permission-aware RAG retrieval service
You are building an enterprise AI research assistant using Retrieval-Augmented Generation (RAG).

Your vector database returns documents with similarity scores. However, some documents are restricted to specific user roles.

You must implement a retrieval service that filters unauthorised documents, ranks relevant results and caches them safely.

Requirements
1. Public documents have an empty allowed_roles set.
2. Restricted documents require at least one matching role.
3. Exclude documents below min_score.
4. Sort documents by descending similarity score.
5. Return a maximum of top_k documents.
6. Cache results to avoid repeated retrieval.
7. Prevent cached results from leaking between users.
8. Prevent callers from modifying cached result lists.
9. Raise ValueError when top_k is less than one.

"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Document:
    document_id: str
    content: str
    score: float
    allowed_roles: frozenset[str]


@dataclass(frozen=True)
class User:
    user_id: int
    roles: frozenset[str]


class SearchService:

    def __init__(self, documents: list[Document]):
        self.documents = tuple(documents)
        self.cache: dict[tuple, tuple[Document, ...]] = {}

    def retrieve(self, query: str) -> tuple[Document, ...]:
        # Simulate scored vector database results
        return self.documents

    @staticmethod
    def can_access(document: Document, user: User) -> bool:
        return not document.allowed_roles or not document.allowed_roles.isdisjoint(
            user.roles
        )

    def search(
        self, query: str, user: User, top_k: int = 3, min_score: float = 0.7
    ) -> list[Document]:
        if top_k < 1:
            raise ValueError("top_k must be positive")

        cache_key = (
            query,
            user.user_id,
            user.roles,
            top_k,
            min_score,
        )

        if cache_key in self.cache:
            return list(self.cache[cache_key])

        candidates = self.retrieve(query)

        results = [
            document
            for document in candidates
            if document.score >= min_score and self.can_access(document, user)
        ]

        results.sort(key=lambda document: document.score, reverse=True)

        self.cache[cache_key] = tuple(results[:top_k])

        return list(self.cache[cache_key])


documents = [
    Document("DOC-01", "Public research", 0.85, frozenset()),
    Document("DOC-02", "Confidential research", 0.98, frozenset({"researcher"})),
    Document("DOC-03", "Financial information", 0.95, frozenset({"finance"})),
    Document("DOC-04", "Product documentation", 0.75, frozenset()),
    Document(
        "DOC-05", "Research guidelines", 0.90, frozenset({"researcher", "manager"})
    ),
]

researcher = User(1, frozenset({"researcher"}))
general_user = User(2, frozenset({"employee"}))

service = SearchService(documents)

for user in (researcher, general_user):
    results = service.search("research", user)
    print([doc.document_id for doc in results])
