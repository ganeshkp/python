"""EXERCISE 2 — Async inference, backpressure, retries, and cancellation (75–90 min).

A batch endpoint calls a simulated asynchronous model provider. It must return
results in input order, respect a concurrency limit, and avoid orphaned work.

Reported problems: output order changes; a semaphore exists but limits nothing;
changing model returns stale cached output; callers mutate cached dictionaries;
invalid requests are retried; timeouts leak outstanding work.

Preserve InferenceClient.generate(prompts, model). Add bounded transient retries,
an attempt timeout and a per-item total timeout that includes queueing/backoff.
Do not retry permanent errors. On failure/cancellation cancel and await sibling
tasks. Cache only successful responses, keyed by model and exact prompt.
The client is single-user and belongs to one event loop; duplicate concurrent
requests may compute twice. Use deterministic fakes, not real API calls.
Discuss shared rate limits, jitter, token budgets, and provider idempotency.
"""

import asyncio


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
        self.provider = provider
        self.semaphore = asyncio.Semaphore(concurrency)
        self.retries = retries
        self.attempt_timeout = attempt_timeout
        self.total_timeout = total_timeout
        self.backoff = backoff
        self.cache = {}

    async def _one(self, prompt, model):
        if prompt in self.cache:
            return self.cache[prompt]
        for attempt in range(self.retries + 1):
            try:
                result = await self.provider(prompt, model)
                self.cache[prompt] = result
                return result
            except Exception:
                if attempt == self.retries:
                    raise

    async def generate(self, prompts: list[str], model: str) -> list[dict]:
        tasks = [asyncio.create_task(self._one(prompt, model)) for prompt in prompts]
        return [await task for task in asyncio.as_completed(tasks)]


async def demonstrate():
    active = peak = 0

    async def provider(prompt, model):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.02 if prompt == "slow" else 0)
            return {"text": prompt, "model": model}
        finally:
            active -= 1

    client = InferenceClient(provider, concurrency=1)
    results = await client.generate(["slow", "fast"], "model-a")
    print("Completion order replaced input order:", [r["text"] for r in results])
    print("Concurrency limit exceeded:", peak > 1)
    results[0]["text"] = "tampered"
    print("Wrong model and mutable cache:", await client.generate(["fast"], "model-b"))


if __name__ == "__main__":
    asyncio.run(demonstrate())
