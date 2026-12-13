import asyncio
import unittest

from SYNGENTA.interview_practice.async_inference.challenge_answer import (
    InferenceClient,
    PermanentError,
    TransientError,
)


class InferenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_input_order(self):
        """Return input order even when the second model request completes first."""
        fast_finished = asyncio.Event()

        async def provider(prompt, model):
            if prompt == "slow":
                await fast_finished.wait()
            else:
                fast_finished.set()
            return {"text": prompt, "model": model}

        result = await InferenceClient(provider).generate(["slow", "fast"], "m")
        self.assertEqual([r["text"] for r in result], ["slow", "fast"])

    async def test_concurrency_limit(self):
        """Bound active provider calls, including calls from a larger batch."""
        active = peak = 0

        async def provider(prompt, model):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            try:
                await asyncio.sleep(0)
                return {"text": prompt, "model": model}
            finally:
                active -= 1

        await InferenceClient(provider, concurrency=1).generate(["a", "b", "c"], "m")
        self.assertEqual(peak, 1)
        self.assertEqual(active, 0)

    async def test_retry_policy(self):
        """Retry transient errors only, with an exact bound on provider attempts."""
        for error, expected_calls in ((TransientError, 3), (PermanentError, 1)):
            calls = 0

            async def provider(prompt, model):
                nonlocal calls
                calls += 1
                raise error("simulated failure")

            with self.subTest(error=error), self.assertRaises(error):
                await InferenceClient(provider, retries=2, backoff=0).generate(
                    ["a"], "m"
                )
            self.assertEqual(calls, expected_calls)

    async def test_transient_recovery_and_cache(self):
        """Recover from a transient failure and isolate model-specific cached copies."""
        calls = 0

        async def provider(prompt, model):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise TransientError("retry")
            return {"text": prompt, "model": model, "usage": {"tokens": 1}}

        client = InferenceClient(provider, backoff=0)
        result = await client.generate(["a"], "m1")
        result[0]["usage"]["tokens"] = 999
        self.assertEqual((await client.generate(["a"], "m1"))[0]["usage"]["tokens"], 1)
        self.assertEqual(calls, 2)
        self.assertEqual((await client.generate(["a"], "m2"))[0]["model"], "m2")
        self.assertEqual(calls, 3)

    async def test_failure_settles_siblings(self):
        """A failed batch cancels and awaits another provider call before raising."""
        started, stopped = asyncio.Event(), asyncio.Event()

        async def provider(prompt, model):
            if prompt == "fail":
                await started.wait()
                raise PermanentError("failed")
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with self.assertRaises(PermanentError):
            await InferenceClient(provider).generate(["wait", "fail"], "m")
        self.assertTrue(stopped.is_set())

    async def test_caller_cancellation(self):
        """Propagate cancellation and await provider cleanup rather than retrying."""
        started, stopped = asyncio.Event(), asyncio.Event()

        async def provider(prompt, model):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        task = asyncio.create_task(InferenceClient(provider).generate(["a"], "m"))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(stopped.is_set())

    async def test_attempt_timeout_cleans_up(self):
        """A hung provider is cancelled and settled when the attempt times out."""
        stopped = asyncio.Event()

        async def provider(prompt, model):
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with self.assertRaises(TimeoutError):
            await InferenceClient(provider, retries=0, attempt_timeout=0.01).generate(
                ["a"], "m"
            )
        self.assertTrue(stopped.is_set())

    async def test_total_timeout_includes_queueing(self):
        """The total deadline expires even while an item waits for a semaphore."""
        calls = 0

        async def provider(prompt, model):
            nonlocal calls
            calls += 1
            return {"text": prompt, "model": model}

        client = InferenceClient(provider, concurrency=1, total_timeout=0.01)
        async with client.semaphore:
            with self.assertRaises(TimeoutError):
                await client.generate(["queued"], "m")
        self.assertEqual(calls, 0)


if __name__ == "__main__":
    unittest.main()
