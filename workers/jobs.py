"""Redis job metadata, bounded uploads on local disk, Celery messages contain only an ID."""
import hashlib
import json
import os
import re
import time
from pathlib import Path
from uuid import uuid4

from celery import Celery
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from redis import Redis, WatchError, RedisError

ROOT = Path(__file__).resolve().parents[1]/".runs"/"jobs"
TTL = 86400
TERMINAL = {"done","failed","cancelled"}
URL = os.getenv("OMNI_BROKER","redis://127.0.0.1:16379/2")
db = Redis.from_url(URL,decode_responses=True,socket_timeout=3,socket_connect_timeout=2)
app = Celery("omni",broker=URL)
app.conf.update(task_default_queue="omnipilot",worker_prefetch_multiplier=1,
                task_ignore_result=True,task_acks_late=True,task_serializer="json",
                accept_content=["json"],broker_transport_options={"visibility_timeout":3600})


def enabled():
    return os.getenv("OMNI_QUEUE")=="1"


def key(job):
    if not re.fullmatch("[0-9a-f]{32}",job):
        raise HTTPException(404,"任务不存在")
    return "omni:job:"+job


def get(job):
    if not enabled():
        raise HTTPException(503,"后台队列未启用")
    data=db.hgetall(key(job))
    if not data:
        raise HTTPException(404,"任务不存在或已过期")
    return data


def change(job,allowed,status,event=None):
    k=key(job)
    with db.pipeline() as pipe:
        while True:
            try:
                pipe.watch(k)
                if pipe.hget(k,"status") not in allowed:
                    return False
                pipe.multi()
                pipe.hset(k,mapping=dict(status=status,updated=time.time()))
                pipe.expire(k,TTL)
                if event:
                    pipe.rpush(k+":events",json.dumps(event))
                    pipe.expire(k+":events",TTL)
                pipe.execute()
                return True
            except WatchError:
                continue


def clean(job):
    key(job)
    root=ROOT/job
    if not root.is_dir() or root.resolve().parent!=ROOT.resolve():
        return
    for f in root.iterdir():
        if f.is_file():
            f.unlink(missing_ok=True)
    root.rmdir()


def enqueue(kind,params,raw=b"",picture=b"",request_id=""):
    if not enabled():
        raise HTTPException(503,"请使用队列启动脚本")
    if request_id and not re.fullmatch(r"[\w-]{1,100}",request_id):
        raise HTTPException(400,"请求标识不合法")
    body=json.dumps([kind,params],sort_keys=True).encode()
    identity=hashlib.sha256(body+hashlib.sha256(raw).digest()+hashlib.sha256(picture).digest()).hexdigest()
    job=hashlib.sha256((request_id or uuid4().hex).encode()).hexdigest()[:32]
    k=key(job)
    try:
        with db.lock(k+":submit",timeout=30,blocking_timeout=10):
            old=db.hgetall(k)
            if old:
                if old["digest"]!=identity:
                    raise HTTPException(409,"同一请求标识不能用于不同任务")
                return dict(id=job,status=old["status"],duplicate=True)
            root=ROOT/job
            root.mkdir(parents=True,exist_ok=True)
            try:
                (root/"request.json").write_bytes(body)
                if raw:
                    (root/("input"+params["ext"])).write_bytes(raw)
                if picture:
                    (root/"upload.img").write_bytes(picture)
                now=time.time()
                with db.pipeline() as pipe:
                    pipe.delete(k+":events")
                    pipe.hset(k,mapping=dict(status="queued",digest=identity,created=now,updated=now))
                    pipe.expire(k,TTL)
                    pipe.execute()
                process.apply_async(args=[job],task_id=job,retry=False)
            except Exception:
                if change(job,{"queued"},"failed",dict(type="error",error="DispatchFailed")) or not db.exists(k):
                    clean(job)
                raise HTTPException(503,"队列提交失败，请检查服务")
            return dict(id=job,status="queued",duplicate=False)
    except RedisError as exc:
        raise HTTPException(503,"Redis 暂不可用") from exc


def execute(job):
    import main
    import study_api
    from memory import project
    root=ROOT/job
    kind,params=json.loads((root/"request.json").read_bytes())
    path=root/("input"+params.pop("ext"))
    if kind=="run":
        yield from main.run(path if path.exists() else main.BASE/"demo.mp4",**params)
        return
    img=root/"upload.img"
    state=dict(params,task_id=uuid4().hex,path=str(path) if path.exists() else "",
               image=str(img) if img.exists() else "",cache=main.cache,db=main.store.db,
               results={},tokens=0,feedback="",steps=0,retries=0,repairs=0)
    if params.get("parent"):
        state.update(project.resume(params["parent"]))
    yield from study_api.stream(state,main.store)


def cancelled(job):
    return change(job,{"queued","cancelling"},"cancelled",dict(type="cancelled"))


@app.task(bind=True,name="omni.process",max_retries=2)
def process(self,job):
    if not change(job,{"queued"},"running"):
        return
    try:
        stream=execute(job)
        try:
            for event in stream:
                if event["type"]=="final":
                    # Finish the generator so the trace is persisted before announcing success.
                    next(stream,None)
                    change(job,{"running"},"done",event)
                    return
                if event["type"]=="error":
                    change(job,{"running"},"failed",event)
                    return
                if not change(job,{"running"},"running",event):
                    return
        finally:
            stream.close()
        change(job,{"running"},"failed",dict(type="error",error="MissingResult"))
    except Exception as exc:
        if isinstance(exc,(TimeoutError,ConnectionError)) and self.request.retries<2:
            if change(job,{"running"},"queued",dict(type="retry",error=type(exc).__name__)):
                raise self.retry(exc=exc,countdown=2**self.request.retries)
        change(job,{"running"},"failed",dict(type="error",error=type(exc).__name__))
    finally:
        change(job,{"cancelling"},"cancelled",dict(type="cancelled"))
        if db.hget(key(job),"status") in TERMINAL:
            clean(job)


def mount(api):
    @api.get("/jobs/config")
    def config():
        return dict(enabled=enabled())

    @api.get("/jobs/{job}")
    def status(job:str):
        data=get(job)
        data.pop("digest",None)
        return data

    @api.post("/jobs/{job}/cancel")
    def cancel(job:str):
        get(job)
        if change(job,{"queued"},"cancelled",dict(type="cancelled")):
            clean(job)
        else:
            change(job,{"running"},"cancelling")
        return status(job)

    @api.get("/jobs/{job}/events")
    def events(job:str):
        get(job)
        def follow():
            cursor=0
            for tick in range(10800):
                state=get(job)["status"]
                for line in db.lrange(key(job)+":events",cursor,-1):
                    cursor+=1
                    yield "data: "+line+"\n\n"
                if state in TERMINAL:
                    return
                if tick%40==0:
                    yield ": heartbeat\n\n"
                time.sleep(.25)
        return StreamingResponse(follow(),media_type="text/event-stream")
