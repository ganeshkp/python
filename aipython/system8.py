"""
Senior Python & AI Engineering Mock Interview
Score a batch of fleet images concurrently without creating a task per image.

scores takes a list of image IDs, an async ID-to-float scorer and a positive
integer limit. Workers take indexed jobs from a shared iterator and fill an
ordered list, including duplicate IDs. TimeoutError becomes None. Other
failures cancel siblings via TaskGroup. Caller cancellation propagates.
Assumes a single event loop and a cooperative scorer enforcing its own
timeout. No cross-process quota, retries or hard timeout is implemented.

Python 3.11+ standard library only. Run example and tests with
python scores_2026_12_25.py
"""

import asyncio
import unittest
from collections.abc import Callable, Awaitable


async def scores(
    ids: list[str], score: Callable[[str], Awaitable[float]], limit: int
) -> list[float | None]:
    if type(limit) is not int or limit < 1:
        raise ValueError("positive integer required")
    jobs = iter(enumerate(ids))
    out = [None] * len(ids)

    async def worker():
        for i, key in jobs:
            try:
                out[i] = await score(key)
            except TimeoutError:
                pass

    async with asyncio.TaskGroup() as group:
        for _ in range(min(limit, len(ids))):
            group.create_task(worker())
    return out


# O(n) scheduling work, O(n) results, O(min(n, limit)) worker state.
async def demo(key):
    if key == "B":
        raise TimeoutError
    return 0.8


class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_example(self):
        self.assertEqual(await scores(list("ABA"), demo, 2), [0.8, None, 0.8])

    async def test_empty(self):
        self.assertEqual(await scores([], demo, 4), [])

    async def test_invalid(self):
        for k in [True, 0, -1, 1.5]:
            with self.assertRaises(ValueError):
                await scores([], demo, k)

    async def test_limit_order(self):
        active = peak = 0

        async def f(key):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01 if key == "1" else 0)
            active -= 1
            return float(key)

        self.assertEqual(await scores(list("1234"), f, 2), [1, 2, 3, 4])
        self.assertEqual(peak, 2)

    async def test_failure(self):
        async def fail(key):
            raise RuntimeError(key)

        with self.assertRaises(ExceptionGroup) as err:
            await scores(["A"], fail, 1)
        self.assertIsInstance(err.exception.exceptions[0], RuntimeError)

    async def test_cancel(self):
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def wait(key):
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        task = asyncio.create_task(scores(["A"], wait, 1))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(stopped.is_set())


if __name__ == "__main__":
    print(asyncio.run(scores(list("ABA"), demo, 2)))
    unittest.main()
