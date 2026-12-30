"""Challenge 1: bounded concurrent read-only tool calls, retries and deadlines.

Python 3.11+, standard library only. Run: python pigment_async_tools.py
Implement ordered results, retry only transient failures, respect a global
deadline, and propagate cancellation. Do not apply this retry policy blindly
to mutations: use durable idempotency and reconcile ambiguous outcomes.
"""
import asyncio
import random
import unittest
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

class TransientError(Exception):
    pass

@dataclass(frozen=True)
class Result:
    key: str
    value: Any = None
    error: str | None = None

async def fetch_many(keys: Sequence[str],
                     fetch: Callable[[str], Awaitable[Any]], *,
                     concurrency: int = 4, attempts: int = 3,
                     per_call: float = 1, deadline: float = 5,
                     base_delay: float = .02) -> list[Result]:
    if min(concurrency, attempts) < 1 or min(per_call, deadline) <= 0 or base_delay < 0:
        raise ValueError("invalid limits")
    sem = asyncio.Semaphore(concurrency)

    async def one(key: str) -> Result:
        for attempt in range(attempts):
            try:
                async with sem:
                    async with asyncio.timeout(per_call):
                        return Result(key, await fetch(key))
            except (TransientError, TimeoutError) as exc:
                if attempt + 1 == attempts:
                    return Result(key, error=type(exc).__name__)
                # Release the permit while backing off.
                await asyncio.sleep(random.uniform(0, base_delay * 2**attempt))
            except Exception as exc:
                return Result(key, error=type(exc).__name__)
        raise AssertionError("unreachable")

    # A global timeout cancels unfinished work; never return misleading partial totals.
    async with asyncio.timeout(deadline):
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(one(key)) for key in keys]
    return [task.result() for task in tasks]

class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_order_retry_and_limit(self):
        active = peak = 0
        calls = {}
        async def fetch(k):
            nonlocal active, peak
            calls[k] = calls.get(k, 0) + 1
            active += 1
            peak = max(peak, active)
            try:
                await asyncio.sleep(.002)
                if k == "a" and calls[k] == 1:
                    raise TransientError()
                if k == "bad":
                    raise ValueError()
                return k.upper()
            finally:
                active -= 1
        out = await fetch_many(["a", "b", "bad"], fetch, concurrency=2)
        self.assertEqual([r.key for r in out], ["a", "b", "bad"])
        self.assertEqual(out[0].value, "A")
        self.assertEqual(out[2].error, "ValueError")
        self.assertEqual(calls["a"], 2)
        self.assertEqual(calls["bad"], 1)
        self.assertLessEqual(peak, 2)

    async def test_global_timeout(self):
        async def slow(k):
            await asyncio.sleep(1)
        with self.assertRaises(TimeoutError):
            await fetch_many(["a"], slow, deadline=.01)

    async def test_empty(self):
        self.assertEqual(await fetch_many([], lambda k: asyncio.sleep(0)), [])

if __name__ == "__main__":
    unittest.main()
