"""Challenge 4: bounded supervisor workflow with specialist nodes.

Run: python pigment_multi_agent.py (offline, standard library).
Optional: pip install langgraph; python pigment_multi_agent.py --graph
Uses the sibling pigment_financial_refactor.py. This is a deterministic
mock of planning and specialist execution, not a live LLM integration.
A production model may propose a typed plan, but trusted code controls
permissions, data access, calculation, verification and termination.
"""

from typing import TypedDict
from decimal import Decimal
import sys
import unittest
from pigment_financial_refactor import analyse, sample, Scope


class State(TypedDict, total=False):
    question: str
    scope: Scope
    route: str
    data: dict
    formula: str
    answer: str


def supervisor(state: State) -> State:
    # Mock intent classifier; replace with schema-constrained LLM if appropriate.
    q = state["question"].lower()
    route = "analyse" if "revenue" in q and "variance" in q else "clarify"
    return {"route": route}


def data_agent(state: State) -> State:
    total, groups = analyse(sample(), state["scope"])
    return {"data": {"total": total, "groups": groups, "snapshot": "demo-v1"}}


def formula_agent(state: State) -> State:
    return {"formula": "actual minus forecast; percentage = delta / forecast"}


def verify_and_report(state: State) -> State:
    data = state["data"]
    total, groups = data["total"], data["groups"]
    for field in ("forecast", "actual"):
        if sum((getattr(g, field) for g in groups.values()), Decimal(0)) != getattr(
            total, field
        ):
            raise ValueError("reconciliation failed")
    delta_sum = sum((g.delta for g in groups.values()), Decimal(0))
    if delta_sum != total.delta:
        raise ValueError("delta mismatch")
    drivers = sorted(groups.items(), key=lambda pair: (pair[1].delta, pair[0]))
    pct = "unavailable" if total.percent is None else f"{total.percent}%"
    return {
        "answer": (
            f"Revenue variance: {total.delta}; {pct}. "
            f"Region deltas: {', '.join(f'{r}: {v.delta}' for r, v in drivers)}. "
            f"Snapshot {data['snapshot']}. {state['formula']}. "
            "Contributions are not proof of causal drivers."
        )
    }


def clarify(state: State) -> State:
    return {"answer": "Please specify the revenue variance question."}


def run(state: State) -> State:
    state = {**state, **supervisor(state)}
    if state["route"] == "clarify":
        return {**state, **clarify(state)}
    state = {**state, **data_agent(state), **formula_agent(state)}
    return {**state, **verify_and_report(state)}


def build_graph():
    from langgraph.graph import StateGraph, START, END

    g = StateGraph(State)
    for name, node in [
        ("supervisor", supervisor),
        ("fanout", lambda state: {}),
        ("data", data_agent),
        ("formula", formula_agent),
        ("report", verify_and_report),
        ("clarify", clarify),
    ]:
        g.add_node(name, node)
    g.add_edge(START, "supervisor")
    # Route to a fan-out node. Parallel nodes write distinct state keys.
    g.add_conditional_edges(
        "supervisor", lambda s: s["route"], {"analyse": "fanout", "clarify": "clarify"}
    )
    g.add_edge("fanout", "data")
    g.add_edge("fanout", "formula")
    g.add_edge(["data", "formula"], "report")
    g.add_edge("report", END)
    g.add_edge("clarify", END)
    return g.compile()


def example():
    return {
        "question": "Explain revenue variance",
        "scope": Scope("t1", frozenset({"UK", "EU", "US"})),
    }


class Tests(unittest.TestCase):
    def test_report(self):
        self.assertIn("-15.00%", run(example())["answer"])

    def test_clarify(self):
        self.assertIn(
            "Please specify", run({**example(), "question": "hello"})["answer"]
        )

    def test_scoped(self):
        scoped = {**example(), "scope": Scope("t1", frozenset({"UK"}))}
        self.assertNotIn("EU:", run(scoped)["answer"])

    def test_verify(self):
        state = {**example(), **data_agent(example()), **formula_agent(example())}
        state["data"]["groups"].pop("UK")
        with self.assertRaises(ValueError):
            verify_and_report(state)


if __name__ == "__main__":
    if "--graph" in sys.argv:
        print(build_graph().invoke(example(), config={"recursion_limit": 10})["answer"])
    else:
        unittest.main()
