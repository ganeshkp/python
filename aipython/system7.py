"""
Implement an AI agent approval gate
An AI agent suggests improvements to website page titles. Before executing a tool call, your application must determine whether the proposed change is authorised.

# The agent generates the following dictionary.
call = {
    "tool": "set_title",
    "page": 1,
    "title": "Fleet reports",
}

# A human publisher has previously approved a specific change.
from dataclasses import dataclass
@dataclass(frozen=True)
class Approval:
    page: int
    title: str
    revision: int
    expires: int

# Implement the following function:
def decide(
    call: dict,
    page: int,
    revision: int,
    now: int,
    approval: Approval | None,
) -> str:
    ...


# Requirements
Return one of four possible decisions.
Decision	Meaning
DENY	Invalid or unauthorised tool call
REVIEW	Missing, expired or mismatched approval
STALE	The page has changed since approval
ALLOW	All validation checks have passed

# Validation rules
1. Only the set_title tool is permitted.
2. The dictionary must contain exactly tool, page and title.
3. The page must be an integer matching the authorised page.
4. Boolean values must be rejected as page IDs.
5. The title must contain between 1 and 70 characters and cannot consist entirely of whitespace.
6. Approval must match the exact page and title.
7. Approval expires when now >= approval.expires.
8. The current page revision must match the approved revision.
9. Apply validation in the order DENY, REVIEW, STALE, ALLOW.

# Constraints
- Python 3.10 or later.
- Standard library only.
- The tool call is untrusted JSON-derived data.
- The authorised page, revision, current time and approval record are trusted inputs.
- All timestamps are integer Unix seconds.
- Do not modify the input.
- Do not perform database or network operations.

"""

from dataclasses import dataclass
import unittest


@dataclass(frozen=True)
class Approval:
    page: int
    title: str
    revision: int
    expires: int


def decide(
    call: dict,
    page: int,
    revision: int,
    now: int,
    approval: Approval | None,
) -> str:
    if type(call) is not dict or call.keys() != {"tool", "page", "title"}:
        return "DENY"

    title = call["title"]

    if (
        call["tool"] != "set_title"
        or type(call["page"]) is not int
        or call["page"] != page
        or type(call["title"]) is not str
        or not 1 <= len(title) <= 70
        or not title.strip()
    ):
        return "DENY"

    if (
        approval is None
        or approval.page != page
        or approval.title != title
        or now >= approval.expires
    ):
        return "REVIEW"

    return "ALLOW" if approval.revision == revision else "STALE"


# For fixed keys and bounded tool names, O(L) worst-case title work and
# O(L) temporary space for strip(), both bounded by the 70-character cap.
CALL = {"tool": "set_title", "page": 1, "title": "Fleet reports"}
OK = Approval(1, "Fleet reports", 7, 200)


class Tests(unittest.TestCase):
    def check(self, expected, call=CALL, approval=OK, now=100, revision=7):
        self.assertEqual(decide(call, 1, revision, now, approval), expected)

    def test_valid(self):
        self.check("ALLOW")

    def test_missing_or_extra(self):
        for call in ({}, CALL | {"approved": True}, None):
            self.check("DENY", call)

    def test_scope(self):
        for value in (True, 1.0, 2, "1"):
            self.check("DENY", CALL | {"page": value})

    def test_tool(self):
        self.check("DENY", CALL | {"tool": "delete"})

    def test_title(self):
        for title in ("", "   ", None, "a" * 71):
            self.check("DENY", CALL | {"title": title})
        self.check("REVIEW", CALL | {"title": "a" * 70})

    def test_approval(self):
        self.check("REVIEW", approval=None)
        self.check("REVIEW", approval=Approval(2, "Fleet reports", 7, 200))
        self.check("REVIEW", CALL | {"title": "Fleet reports "})

    def test_expiry(self):
        self.check("ALLOW", now=199)
        self.check("REVIEW", now=200, revision=8)

    def test_stale(self):
        self.check("STALE", revision=8)


if __name__ == "__main__":
    print(decide(CALL, 1, 7, 100, OK))  # ALLOW
    unittest.main(verbosity=2)
