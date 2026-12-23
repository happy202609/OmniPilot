from typing import Literal
import hashlib
import json
import re
import tempfile
from pathlib import Path
from mcp_tools.adapter import updates
from time import perf_counter
from uuid import uuid4

from fastapi import Form, UploadFile, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from harness.study import build, vision_ready
from models import gateway
from observability.tracer import Trace
import study_tools
from memory import project

BASE = Path(__file__).parent
graph = build()


def stream(state,store):
    trace = Trace(state["task_id"],state["task_id"])
    start = perf_counter()
    try:
        for update in updates(graph,state):
            state.update(next(iter(update.values())))
            event = state["event"]
            yield trace.add(event,start)
            if event["type"]=="error":
                return
            start = perf_counter()
        results = state["results"]
        files = [v["file"] for v in results.values() if "file" in v]
        files.extend(results.get("validate_artifact",{}).get("files",[]))
        yield trace.add(dict(type="final",project=project.publish(state),answer=results["finish"]["answer"],
               evidence=results.get("search",{}),vision=results.get("vision",{}).get("text"),
               files={f:"/artifacts/"+trace.task+"/"+f for f in files}), start)
    except Exception as exc:
        yield trace.add(dict(type="error",error=type(exc).__name__),start)
    finally:
        store.access(trace.id,trace.events)


async def read(file,limit):
    data = await file.read(limit+1)
    if not 0<len(data)<=limit:
        raise HTTPException(413,"Invalid file size")
    return data


def mount(app,store,cache):
    @app.get("/health/storage")
    def health():
        import psycopg
        from redis import RedisError
        from retrieval import MODEL
        result = dict(redis="disabled",postgres="disabled",pgvector="disabled",
                      bge=all((MODEL/f).is_file() for f in ["tokenizer.json","model_quantized.onnx"]))
        if cache is not None:
            try:
                result["redis"] = "ok" if cache.ping() else "unavailable"
            except RedisError:
                result["redis"] = "unavailable"
        if store.db:
            try:
                with psycopg.connect(store.db,connect_timeout=3) as conn:
                    result["postgres"]="ok"
                    version = conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
                    result["pgvector"]=version[0] if version else "missing"
            except psycopg.Error:
                result["postgres"]="unavailable"
        return result

    @app.get("/")
    def home():
        return FileResponse(BASE/"index.html")

    @app.get("/artifacts/{task}/{name}")
    def artifact(task:str,name:str):
        if not re.fullmatch("[0-9a-f]{32}",task) or not (
            name in {"frame.jpg","clip.mp4","notes.md","edit.json"}
            or re.fullmatch(r"clip_0[1-5]\.(mp4|srt)", name)) :
            raise HTTPException(404)
        path = study_tools.OUTPUT/task/name
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path,filename=name)

    @app.post("/study")
    async def study(question:str=Form(...,min_length=1,max_length=500),
                    background:bool=Form(False), request_id:str=Form(""),
                    parent:str=Form(""), keep_project:bool=Form(False),
                    strategy:Literal["compact","full","window","summary"]=Form("summary"),
                    reflect:bool=Form(True), keyword:str=Form("",max_length=80), online:bool=Form(False), hybrid:bool=Form(False),
                    media:UploadFile|None=None, image:UploadFile|None=None,
                    document:UploadFile|None=None, captions:UploadFile|None=None):
        restored = {}
        if parent:
            if any((media,image,document,captions)):
                raise HTTPException(400,"修改历史版本时无需重新上传")
            try:
                restored = project.resume(parent)
            except (ValueError,OSError):
                raise HTTPException(404,"项目不可用")
            online = False
        if online and not gateway.enabled():
            raise HTTPException(400,"请先配置 MODEL_KEY 并重启，或关闭在线模式")
        raw = await read(media,64*1024**2) if media else b""
        ext = Path(media.filename or "").suffix.lower() if media else ""
        if media and ext not in (".wav",".mp3",".m4a",".mp4"):
            raise HTTPException(400,"MP4 / WAV / MP3 / M4A only")
        picture = await read(image,6*1024**2) if image else b""
        if picture and online and not vision_ready():
            raise HTTPException(400,"当前只配置了 DeepSeek 文本模型。请移除图片，或配置独立视觉模型。")
        if picture and not picture.startswith((b"\xff\xd8\xff",b"\x89PNG\r\n\x1a\n")):
            raise HTTPException(400,"JPEG or PNG only")
        try:
            text = (await read(document,128000)).decode("utf-8-sig") if document else ""
            sub = (await read(captions,128000)).decode("utf-8-sig") if captions else ""
            if sub:
                study_tools.subtitle(sub)
        except ValueError:
            raise HTTPException(400,"请检查 UTF-8 编码及 SRT 时间戳")
        if not any((text,sub,picture,raw,parent)):
            raise HTTPException(400,"请至少提供一份资料")
        if picture and not online and not (text or sub or raw):
            raise HTTPException(400,"单独图片理解需要开启在线模式")

        if background:
            from workers.jobs import enqueue
            from starlette.concurrency import run_in_threadpool
            params = dict(ext=ext,strategy=strategy,reflect=reflect,question=question,
                term=keyword.strip(),hybrid=hybrid,online=online,video=ext==".mp4",
                digest=hashlib.sha256(raw).hexdigest(),subtitle=sub,text=text,
                parent=parent,keep_project=keep_project)
            return await run_in_threadpool(enqueue,"study",params,raw,picture,request_id)

        def events():
            with tempfile.TemporaryDirectory() as d:
                path = Path(d)/("input"+ext)
                img = Path(d)/"upload.img"
                if raw:
                    path.write_bytes(raw)
                if picture:
                    img.write_bytes(picture)
                state = dict(strategy=strategy,reflect=reflect,repairs=0,task_id=uuid4().hex,path=str(path) if raw else "",
                    question=question,term=keyword.strip(),hybrid=hybrid,db=store.db,online=online,video=ext==".mp4",
                    digest=hashlib.sha256(raw).hexdigest(),cache=cache,
                    subtitle=sub,text=text,image=str(img) if picture else "",
                    results={},tokens=0,feedback="",steps=0,retries=0)
                state["keep_project"] = keep_project
                state.update(restored)
                for event in stream(state,store):
                    yield "event: "+event["type"]+"\ndata: "+json.dumps(event)+"\n\n"
        return StreamingResponse(events(),media_type="text/event-stream")


