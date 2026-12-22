"""
Build a credit-based AI inference endpoint
You are developing a SaaS application that allows customers to generate AI-powered website recommendations.

Each successful job submission consumes one credit.

A customer currently has one remaining credit and submits two requests simultaneously.

Your application must ensure that only one request succeeds.

Requirements
1. Use FastAPI dependency injection to obtain a database connection.
2. Create a separate connection for each request.
3. Close the connection after processing.
4. Deduct one credit for every accepted job.
5. Prevent concurrent requests from overspending credits.
6. Insert the job and deduct the credit in the same transaction.
7. Roll back the credit deduction if job creation fails.
8. Return HTTP 429 when no credits remain.
9. Generate a unique job ID.
10. Use SQLite for this exercise.

Assume an authenticated demo tenant named "demo".

"""

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field


class Job(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def build_app(path):
    def connect():
        return sqlite3.connect(path, timeout=5, check_same_thread=False)

    db = connect()
    try:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS quota(tenant TEXT PRIMARY KEY, credits INTEGER)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, tenant TEXT, body TEXT)"
            )
            db.execute("INSERT OR IGNORE INTO quota VALUES ('demo', 1)")
    finally:
        db.close()

    app = FastAPI()

    def get_db():
        db = connect()
        try:
            yield db
        finally:
            db.close()

    @app.post("/jobs", status_code=202)
    def submit(job: Job, db: sqlite3.Connection = Depends(get_db)):
        job_id = uuid4().hex
        # One conditional write prevents a read/check/write race.
        # The context commits before the response and rolls back on error.
        with db:
            changed = db.execute(
                "UPDATE quota SET credits=credits-1 WHERE tenant=? AND credits>0",
                ("demo",),
            ).rowcount
            if not changed:
                raise HTTPException(429, "No credits")
            db.execute("INSERT INTO jobs VALUES (?,?,?)", (job_id, "demo", job.text))
        return {"job_id": job_id}

    return app


# Fixed SQL count. Indexed work O(log T + log J) for T tenants and J jobs
# plus O(L) text handling and O(L) request space. Lock waits vary.
class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "test.db"
        self.client = TestClient(build_app(path), raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.db = sqlite3.connect(path)
        self.addCleanup(self.db.close)

    def post(self, text="Check this page"):
        return self.client.post("/jobs", json={"text": text})

    def state(self):
        return self.db.execute(
            "SELECT credits,(SELECT COUNT(*) FROM jobs) FROM quota"
        ).fetchone()

    def test_success(self):
        r = self.post()
        self.assertEqual(r.status_code, 202)
        self.assertTrue(r.json()["job_id"])
        self.assertEqual(self.state(), (0, 1))

    def test_invalid(self):
        for value in ("", "x" * 2001, None):
            self.assertEqual(self.post(value).status_code, 422)
        self.assertEqual(self.state(), (1, 0))

    def test_race(self):
        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(lambda _: self.post().status_code, range(2)))
        self.assertEqual(sorted(codes), [202, 429])
        self.assertEqual(self.state(), (0, 1))

    def test_rollback(self):
        self.db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON jobs BEGIN SELECT RAISE(ABORT,'fail'); END"
        )
        self.assertEqual(self.post().status_code, 500)
        self.assertEqual(self.state(), (1, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
else:
    app = build_app("interview_demo.db")
