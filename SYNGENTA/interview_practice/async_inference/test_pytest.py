import asyncio

import pytest

from SYNGENTA.interview_practice.async_inference.challenge_answer import (
    InferenceClient,
    PermanentError,
    TransientError,
)


def test_input_order():
    """Return input order even when the second model request completes first."""

    async def scenario():
        fast_finished = asyncio.Event()

        async def provider(prompt, model):
            if prompt == "slow":
                await fast_finished.wait()
            else:
                fast_finished.set()
            return {"text": prompt, "model": model}

        result = await InferenceClient(provider).generate(["slow", "fast"], "m")
        assert [r["text"] for r in result] == ["slow", "fast"]

    asyncio.run(scenario())


def test_concurrency_limit():
    """Bound active provider calls, including calls from a larger batch."""

    async def scenario():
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
        assert peak == 1
        assert active == 0

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "error,expected_calls", [(TransientError, 3), (PermanentError, 1)]
)
def test_retry_policy(error, expected_calls):
    """Retry transient errors only, with an exact bound on provider attempts."""

    async def scenario():
        calls = 0

        async def provider(prompt, model):
            nonlocal calls
            calls += 1
            raise error("simulated failure")

        with pytest.raises(error):
            await InferenceClient(provider, retries=2, backoff=0).generate(["a"], "m")
        assert calls == expected_calls

    asyncio.run(scenario())


def test_transient_recovery_and_cache():
    """Recover from a transient failure and isolate model-specific cached copies."""

    async def scenario():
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
        assert (await client.generate(["a"], "m1"))[0]["usage"]["tokens"] == 1
        assert calls == 2
        assert (await client.generate(["a"], "m2"))[0]["model"] == "m2"
        assert calls == 3

    asyncio.run(scenario())


def test_failure_settles_siblings():
    """A failed batch cancels and awaits another provider call before raising."""

    async def scenario():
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

        with pytest.raises(PermanentError):
            await InferenceClient(provider).generate(["wait", "fail"], "m")
        assert stopped.is_set()

    asyncio.run(scenario())


def test_caller_cancellation():
    """Propagate cancellation and await provider cleanup rather than retrying."""

    async def scenario():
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
        with pytest.raises(asyncio.CancelledError):
            await task
        assert stopped.is_set()

    asyncio.run(scenario())


def test_attempt_timeout_cleans_up():
    """A hung provider is cancelled and settled when the attempt times out."""

    async def scenario():
        stopped = asyncio.Event()

        async def provider(prompt, model):
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with pytest.raises(TimeoutError):
            await InferenceClient(provider, retries=0, attempt_timeout=0.01).generate(
                ["a"], "m"
            )
        assert stopped.is_set()

    asyncio.run(scenario())


def test_total_timeout_includes_queueing():
    """The total deadline expires even while an item waits for a semaphore."""

    async def scenario():
        calls = 0

        async def provider(prompt, model):
            nonlocal calls
            calls += 1
            return {"text": prompt, "model": model}

        client = InferenceClient(provider, concurrency=1, total_timeout=0.01)
        async with client.semaphore:
            with pytest.raises(TimeoutError):
                await client.generate(["queued"], "m")
        assert calls == 0

    asyncio.run(scenario())
