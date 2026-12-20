import asyncio
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Path,
    Request,
)


# Simulated external microservices
async def mock_service(
    request: Request,
) -> httpx.Response:

    service, vehicle_id = request.url.path.strip("/").split("/")
    vehicle_id = int(vehicle_id)

    if service == "vehicles":
        await asyncio.sleep(0.3)

        if vehicle_id == 999:
            return httpx.Response(503)

        return httpx.Response(
            200,
            json={
                "id": vehicle_id,
                "registration": "AB12CDE",
            },
        )

    if service == "locations":
        await asyncio.sleep(0.5)

        if vehicle_id == 102:
            return httpx.Response(503)

        return httpx.Response(
            200,
            json={
                "latitude": 52.768,
                "longitude": -2.378,
            },
        )

    if service == "performance":
        await asyncio.sleep(2 if vehicle_id == 103 else 0.7)
        return httpx.Response(200, json={"score": 87})

    return httpx.Response(404)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(
        base_url="https://internal.example.com",
        transport=httpx.MockTransport(mock_service),
        timeout=1.0,
    ) as client:
        app.state.client = client
        yield


app = FastAPI(lifespan=lifespan)


async def get_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.client


async def fetch_data(
    client: httpx.AsyncClient,
    path: str,
) -> dict | None:

    try:
        async with asyncio.timeout(1):
            response = await client.get(path)
            response.raise_for_status()

            data = response.json()
            return data if isinstance(data, dict) else None

    except (httpx.HTTPError, TimeoutError, ValueError):
        return None


@app.get("/vehicles/{vehicle_id}")
async def get_vehicle_summary(
    vehicle_id: Annotated[int, Path(gt=0)],
    client: httpx.AsyncClient = Depends(get_client),
) -> dict:

    vehicle, location, performance = await asyncio.gather(
        fetch_data(client, f"/vehicles/{vehicle_id}"),
        fetch_data(client, f"/locations/{vehicle_id}"),
        fetch_data(client, f"/performance/{vehicle_id}"),
    )

    if vehicle is None:
        raise HTTPException(
            status_code=502,
            detail="Vehicle service unavailable",
        )

    return {
        "vehicle": vehicle,
        "location": location,
        "performance": performance,
    }


# Run using uvicorn on command line
# uvicorn system2:app --reload
