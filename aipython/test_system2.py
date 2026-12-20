import httpx
from fastapi.testclient import TestClient

from system2 import app, get_client

def test_location_failures():
