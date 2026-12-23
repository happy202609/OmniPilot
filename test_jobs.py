"""Queue contracts. Redis-backed tests run on the CI Redis service."""
import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis

import main
from workers import jobs

client=TestClient(main.app)


def test_disabled(monkeypatch):
    monkeypatch.delenv("OMNI_QUEUE",raising=False)
    assert not client.get("/jobs/config").json()["enabled"]
    assert client.post("/run",data={"background":True}).status_code==503


@pytest.fixture
def queue(tmp_path,monkeypatch):
    if not os.getenv("REDIS_URL"):
        pytest.skip("Redis integration requires REDIS_URL")
    monkeypatch.setenv("OMNI_QUEUE","1")
    monkeypatch.setenv("OMNI_OFFLINE","1")
    monkeypatch.setattr(jobs,"ROOT",tmp_path)
    monkeypatch.setattr(jobs,"db",Redis.from_url(os.environ["REDIS_URL"],decode_responses=True))
    sent=[]
    monkeypatch.setattr(jobs.process,"apply_async",lambda **kw:sent.append(kw["task_id"]))
    yield sent
    for job in sent:
        k=jobs.key(job)
        jobs.db.delete(k,k+":events")


def test_dedup_cancel(queue):
    data=dict(background=True,request_id=uuid4().hex)
    job=client.post("/run",data=data).json()["id"]
    assert client.post("/run",data=data).json()["duplicate"]
    assert queue==[job]
    assert client.post("/run",data=dict(data,question="other")).status_code==409
    assert client.post(f"/jobs/{job}/cancel").json()["status"]=="cancelled"
    jobs.process.run(job)
    assert not (jobs.ROOT/job).exists()
    assert client.get(f"/jobs/{job}").json()["status"]=="cancelled"


def test_done_replay(queue):
    r=client.post("/study",data=dict(question="查找 hello",background=True),
                  files={"document":("note.txt",b"hello")})
    job=r.json()["id"]
    jobs.process.run(job)
    url=f"/jobs/{job}"
    events=client.get(url+"/events").text
    assert '"final"' in events
    assert client.post(url+"/cancel").json()["status"]=="done"
    jobs.process.run(job)
    assert client.get(url+"/events").text==events
    assert not (jobs.ROOT/job).exists()


def test_cancel_running(queue,monkeypatch):
    job=client.post("/run",data=dict(background=True)).json()["id"]
    def work(job):
        assert client.post(f"/jobs/{job}/cancel").json()["status"]=="cancelling"
        yield {"type":"tool"}
        raise AssertionError("execution continued")
    monkeypatch.setattr(jobs,"execute",work)
    jobs.process.run(job)
    assert client.get(f"/jobs/{job}").json()["status"]=="cancelled"


def test_invalid_id(queue):
    assert client.get("/jobs/invalid").status_code==404
    assert client.post("/run",data=dict(background=True,request_id="../bad")).status_code==400
