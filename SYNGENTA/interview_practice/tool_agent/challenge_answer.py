"""Reference solution: authenticated tool dispatch with replay protection.

Tools are explicit Python operations on owned in-memory state, never eval/exec.
The lock makes authorization/action/audit/cache atomic within this Agent only.
For durable or distributed side effects, use a transactional idempotency store.
"""

import copy
import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    user_id: str
    tenant_id: str
    role: str


class Agent:
    def __init__(self, tickets: dict, max_steps: int = 5):
        if type(max_steps) is not int or max_steps <= 0:
            raise ValueError("max_steps must be a positive integer")
        self.tickets = copy.deepcopy(tickets)
        self.max_steps = max_steps
        self.audit = []
        self.cache = {}
        self._lock = threading.Lock()

    def run(self, calls: list[dict], user: User) -> list[dict]:
        """Execute only caller-supplied, validated calls under authenticated access."""
        if not isinstance(calls, list) or len(calls) > self.max_steps:
            raise ValueError("plan exceeds max_steps or is not a list")
        results = []
        with self._lock:
            for call in calls:
                if not isinstance(call, dict) or set(call) != {
                    "id",
                    "name",
                    "arguments",
                }:
                    raise ValueError("invalid call schema")
                if not isinstance(call["id"], str) or not call["id"]:
                    raise ValueError("call ID must be a nonempty string")
                name, args = call["name"], call["arguments"]
                if name not in ("read_ticket", "close_ticket"):
                    raise ValueError("unknown tool")
                if not isinstance(args, dict) or set(args) != {"ticket_id"}:
                    raise ValueError("invalid tool arguments")
                ticket_id = args["ticket_id"]
                if not isinstance(ticket_id, str) or not ticket_id:
                    raise ValueError("ticket_id must be a nonempty string")
                ticket = self.tickets.get(ticket_id)
                # Check current authorization even when a replay is cached.
                if ticket is None or ticket["tenant_id"] != user.tenant_id:
                    raise PermissionError("ticket unavailable")
                if user.role not in ("viewer", "operator"):
                    raise PermissionError("unknown role")
                if name == "close_ticket" and user.role != "operator":
                    raise PermissionError("close_ticket requires operator")
                key = (user.tenant_id, user.user_id, call["id"])
                signature = (name, ticket_id)
                if key in self.cache:
                    old_signature, result = self.cache[key]
                    if old_signature != signature:
                        raise ValueError("call ID reused for a different action")
                else:
                    if name == "close_ticket":
                        ticket["status"] = "closed"
                        self.audit.append((user.user_id, ticket_id))
                    result = copy.deepcopy(ticket)
                    self.cache[key] = (signature, result)
                results.append(copy.deepcopy(result))
                # Ticket content (including a next_call field) is data only.
        return results


def demonstrate():
    agent = Agent({"A": {"tenant_id": "alpha", "status": "open", "text": "Example"}})
    call = {"id": "c1", "name": "close_ticket", "arguments": {"ticket_id": "A"}}
    try:
        agent.run([call], User("viewer", "alpha", "viewer"))
    except PermissionError:
        print("Viewer action denied: True")
    agent.run([call, call], User("operator", "alpha", "operator"))
    print("Replayed action produced one audit entry:", len(agent.audit) == 1)


if __name__ == "__main__":
    demonstrate()
