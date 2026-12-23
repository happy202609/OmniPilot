import hashlib, json, os, tempfile, re
from pathlib import Path
from mcp_tools.adapter import updates
from time import perf_counter
from uuid import uuid4
from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from settings import load_settings
from harness.graph import build
from harness.executor import connect
from memory import manager
from memory.checkpoint import Store
from observability.tracer import Trace

load_settings()
from workers import jobs
from starlette.concurrency import run_in_threadpool
app = FastAPI(title="OmniPilot")
BASE = Path(__file__).parent
DB = os.getenv("DATABASE_URL")
store = Store(BASE/".runs",DB)
cache = connect()
graph = build(cache)


def run(path, question, thread_id=None, resume_id=None):
    task = resume_id or uuid4().hex
    thread = thread_id or task
    trace = Trace(task,thread)
    started = perf_counter()
    try:
        with path.open("rb") as f:
            digest = hashlib.file_digest(f,"sha256").hexdigest()
        state = manager.prepare(store,task,thread,path,digest,question,bool(resume_id))
        for update in updates(graph,state):
            state.update(next(iter(update.values())))
            event = state["event"]
            if event["type"]=="tool":
                store.save(state)
            if event["type"]=="final":
                manager.remember(store,state)
            row = trace.add(event,started)
            if row["type"] in ("error","final"):
                break
            store.access(trace.id,trace.events)
            yield row
            started = perf_counter()
    except Exception as exc:
        row = trace.add(dict(type="error",error=type(exc).__name__),started)
    try:
        store.access(trace.id,trace.events)
        if DB:
            row["postgres"]="saved"
    except Exception:
        row["storage_error"]=True
    yield row


@app.get("/traces/{trace_id}")
def replay(trace_id: str):
    if not re.fullmatch("[0-9a-f]{32}",trace_id):
        raise HTTPException(404)
    rows = store.access(trace_id)
    if not rows:
        raise HTTPException(404)
    return rows


jobs.mount(app)

@app.post("/run")
async def submit(question: str=Form("黑屏和静音是否同时发生？",max_length=500),
                 background: bool=Form(False), request_id: str=Form(""),
                 video: UploadFile | None=None,
                 thread_id: str | None=Form(None,pattern=r"^[a-zA-Z0-9_-]{1,64}$"),
                 resume_id: str | None=Form(None,pattern=r"^[a-f0-9]{32}$")):
    content = await video.read(32*1024*1024+1) if video else None
    if content is not None and (len(content)>32*1024*1024 or content[4:8]!=b"ftyp"):
        raise HTTPException(400,"Expected MP4 up to 32 MiB")

    if background:
        return await run_in_threadpool(jobs.enqueue,"run",dict(question=question,thread_id=thread_id,
            resume_id=resume_id,ext=".mp4"),content or b"",b"",request_id)

    def stream():
        with tempfile.TemporaryDirectory() as d:
            path = BASE/"demo.mp4"
            if content is not None:
                path = Path(d)/"input.mp4"
                path.write_bytes(content)
            for e in run(path,question,thread_id,resume_id):
                yield "event: "+e["type"]+"\ndata: "+json.dumps(e)+"\n\n"
    return StreamingResponse(stream(),media_type="text/event-stream")


from study_api import mount
mount(app,store,cache)

import dashboard
dashboard.mount(app)
