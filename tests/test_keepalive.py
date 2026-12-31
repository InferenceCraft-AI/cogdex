"""A slow request stays open in the Mac app, and still says how it ended."""

import asyncio
import json

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from cogdex.keepalive import KeepAlive

WAIT = {"X-Cogdex-Wait": "1"}


@pytest.fixture
def client():
    app = FastAPI()

    @app.post("/work")
    async def work(seconds: float = 0, fail: str = ""):
        await asyncio.sleep(seconds)
        if fail == "known":
            raise HTTPException(status_code=503, detail="The download stopped.")
        if fail == "crash":
            raise RuntimeError("secret detail")
        return {"ready": True}

    app.add_middleware(KeepAlive, first=0.05, every=0.05)
    return TestClient(app, raise_server_exceptions=False)


def test_a_quick_reply_is_unchanged(client):
    assert client.post("/work", headers=WAIT).json() == {"ready": True}
    failed = client.post("/work?fail=known", headers=WAIT)
    assert (failed.status_code, failed.json()) == (503, {"detail": "The download stopped."})


def test_a_slow_reply_is_kept_open_with_spaces(client):
    reply = client.post("/work?seconds=0.3", headers=WAIT)
    assert reply.text.startswith("   ")
    assert json.loads(reply.text) == {"late_status": 200, "late_body": {"ready": True}}


def test_a_slow_failure_keeps_its_status_and_reason(client):
    reply = client.post("/work?seconds=0.1&fail=known", headers=WAIT)
    assert reply.json() == {"late_status": 503, "late_body": {"detail": "The download stopped."}}
    crashed = client.post("/work?seconds=0.1&fail=crash", headers=WAIT)
    assert crashed.json() == {"late_status": 500, "late_body": None}


def test_other_programs_get_the_plain_reply(client):
    assert client.post("/work?seconds=0.1").json() == {"ready": True}
