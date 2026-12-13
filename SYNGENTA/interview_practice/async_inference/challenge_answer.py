"""Reference solution: bounded async inference for a single event loop/user.

Timeouts rely on the provider honoring cooperative cancellation. Cache entries
are model/prompt-specific snapshots. Concurrent duplicate misses may compute
twice; this implementation does not provide distributed single-flight or TTLs.
"""

import asyncio
import copy
import math


class TransientError(Exception):
    pass


class PermanentError(Exception):
    pass


class InferenceClient:
    def __init__(
        self,
        provider,
        concurrency=2,
        retries=2,
        attempt_timeout=1.0,
        total_timeout=5.0,
        backoff=0.01,
    ):
        if type(concurrency) is not int or concurrency <= 0:
            raise ValueError("concurrency must be a positive integer")
        if type(retries) is not int or retries < 0:
            raise ValueError("retries must be a nonnegative integer")
        for name, value in (
            ("attempt_timeout", attempt_timeout),
            ("total_timeout", total_timeout),
            ("backoff", backoff),
        ):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"invalid {name}")
            if name != "backoff" and value == 0:
                raise ValueError(f"{name} must be positive")
        self.provider = provider
        self.semaphore = asyncio.Semaphore(concurrency)
        self.retries = retries
        self.attempt_timeout = attempt_timeout
        self.total_timeout = total_timeout
        self.backoff = backoff
        self.cache = {}

    async def _one(self, prompt, model):
        key = (model, prompt)
        if key in self.cache:
            return copy.deepcopy(self.cache[key])
        for attempt in range(self.retries + 1):
            try:
                async with self.semaphore:
                    result = await asyncio.wait_for(
                        self.provider(prompt, model), self.attempt_timeout
                    )
                if (
                    not isinstance(result, dict)
                    or not isinstance(result.get("text"), str)
                    or result.get("model") != model
                ):
                    raise PermanentError("invalid provider response")
                self.cache[key] = copy.deepcopy(result)
                return copy.deepcopy(result)
            except (TransientError, TimeoutError):
                if attempt == self.retries:
                    raise
                # Release the semaphore during backoff; the outer deadline still applies.
                await asyncio.sleep(self.backoff * 2 ** min(attempt, 10))

    async def generate(self, prompts: list[str], model: str) -> list[dict]:
        """Preserve input order and settle all batch tasks before returning or raising."""
        if not isinstance(prompts, list) or any(
            not isinstance(p, str) for p in prompts
        ):
            raise ValueError("prompts must be a list of strings")
        if not isinstance(model, str) or not model:
            raise ValueError("model must be a nonempty string")
        tasks = [
            asyncio.create_task(
                asyncio.wait_for(self._one(prompt, model), self.total_timeout)
            )
            for prompt in prompts
        ]
        try:
            return await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise


async def demonstrate():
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

    client = InferenceClient(provider, concurrency=1)
    print(
        "Input order preserved:", await client.generate(["first", "second"], "model-a")
    )
    print("Concurrency limit respected:", peak == 1)
    print("Changed model respected:", await client.generate(["first"], "model-b"))


if __name__ == "__main__":
    asyncio.run(demonstrate())
