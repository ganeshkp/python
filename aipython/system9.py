"""
Implement an asynchronous FastAPI classification endpoint
Your company operates a customer support application. An external AI service classifies incoming support tickets into one of three queues.
- billing
- device
- manual
The external service provides the following endpoint.
GET https://classifier.invalid/predict/81

Example response:
{
    "queue": "device",
    "confidence": 0.94
}

Implement a FastAPI application that exposes:
GET /triage/{ticket}

Required function signature
def make_app(transport=None) -> FastAPI:
    ...

The optional transport argument allows an HTTPX mock transport to be injected during testing.

Requirements
1. Create a shared httpx.AsyncClient during application startup.
2. Close the client during application shutdown.
3. Use FastAPI dependency injection to provide the client.
4. Perform the classification asynchronously.
5. Enforce a 300 ms overall deadline.
6. Accept only positive integer ticket IDs.
7. Validate the classifier's response.
8. Return only the permitted queue field.
9. Handle failures using appropriate HTTP status codes.
10. Allow unexpected programming errors and application cancellation to propagate.

Expected behaviour
Scenario	HTTP status
Valid classification	200
Invalid ticket ID	422
Classifier timeout	504
Classifier HTTP error	502
Malformed JSON	502
Unknown queue	502

Constraints
- Python 3.11 or later.
- FastAPI and HTTPX are permitted.
- Do not create an HTTP client for every request.
- Do not use synchronous HTTP calls.
- Do not implement retries.
- Assume authentication and ticket ownership have already been verified.
- Assume classifier responses are small.

Additional consideration
Explain why configuring an HTTP client's individual network timeouts may be insufficient to enforce an overall request deadline.

"""

import asyncio
import unittest
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Depends, HTTPException, Path


async def get_client(request: Request):
    return request.app.state.client


def make_app(transport=None):

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            base_url="https://classifier.invalid", transport=transport
        ) as client:
            app.state.client = client

            yield

    app = FastAPI(lifespan=lifespan)

    @app.get("/triage/{ticket}")
    async def triage(ticket: int = Path(gt=0), client=Depends(get_client)):
        try:
            async with asyncio.timeout(0.3):
                response = await client.get(f"predict/{ticket}")
                response.raise_for_status()
                data = response.json()
        except (TimeoutError, httpx.TimeoutException):
            raise HTTPException(504, "Classifier timeout")
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "Bad Classifier reply")

        if not isinstance(data, dict) or data.get("queue") not in (
            "billing",
            "device",
            "manual",
        ):
            raise HTTPException(502, "Bad classifier reply")
        return {"queue": data["queue"]}

    return app


# O(B) decoding time and storage for B response bytes. No batch state.
async def fake(request):
    n = int(request.url.path.split("/")[-1])
    if n == 2:
        raise httpx.ReadTimeout("slow")

    if n == 3:
        return httpx.Response(503)

    if n == 4:
        return httpx.Response(200, content=b"bad")

    if n == 5:
        return httpx.Response(200, json={"queue": []})

    if n == 6:
        await asyncio.sleep(1)

    return httpx.Response(200, json={"queue": "device", "private": 1})


@asynccontextmanager
async def session(app: FastAPI):
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as api:
            yield api


class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_lifecycle(self):
        app = make_app(httpx.MockTransport(fake))

        async with session(app) as api:
            shared = app.state.client

            for _ in range(2):
                self.assertEqual(
                    (await api.get("triage/1")).json(),
                    {"queue": "device"},
                )
                self.assertIs(app.state.client, shared)
                self.assertFalse(shared.is_closed)
        self.assertTrue(shared.is_closed)

    async def test_errors(self):
        app = make_app(httpx.MockTransport(fake))
        async with session(app) as api:
            for n, status in [
                (0, 422),
                (2, 504),
                (3, 502),
                (4, 502),
                (5, 502),
                (6, 504),
            ]:
                with self.subTest(ticket=n):
                    self.assertEqual((await api.get(f"triage/{n}")).status_code, status)


async def demo():
    async with session(make_app(httpx.MockTransport(fake))) as api:
        print((await api.get("triage/1")).json())


if __name__ == "__main__":
    asyncio.run(demo())
    unittest.main()
