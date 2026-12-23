"""Local by default. Only the backend selects the transport."""
import os
from .client import VideoClient


def updates(graph,state):
    mode = os.getenv("OMNI_VIDEO_BACKEND","local").lower()
    if mode not in ("mcp","local"):
        raise ValueError("OMNI_VIDEO_BACKEND must be local or mcp")
    if mode == "local":
        yield from graph.stream(state.copy(),stream_mode="updates")
        return
    from study_tools import OUTPUT
    client = VideoClient(state,OUTPUT)
    try:
        for update in graph.stream(dict(state,video_client=client),stream_mode="updates"):
            event = next(iter(update.values()))["event"]
            if client.calls:
                event["mcp"] = client.calls
                client.calls = []
            yield update
    finally:
        client.close()


def study_call(s,name,tool,args):
    client = s.get("video_client")
    if client is None or name not in ("frame","clip"):
        return tool.fn(s,**args)
    from study_tools import selected
    a,b = selected(s,args["index"])
    result = client.call("extract_frames" if name=="frame" else "clip_video",start=a,end=b)
    if result.get("file") != ("frame.jpg" if name=="frame" else "clip.mp4"):
        raise ValueError("unexpected output")
    return dict(result,index=args["index"])


def render_remote(s,clip,spec,retry,captions):
    args = dict(slot=int(clip["id"].split("_")[1]),start=clip["start"],end=clip["end"],
                ratio=spec["ratio"],retry=retry)
    if spec["subtitles"]:
        args["srt"] = captions(s["results"]["transcribe"]["rows"],clip)
    result = s["video_client"].call("add_subtitles" if spec["subtitles"] else "render_clip",**args)
    if result.get("file") != clip["id"]+".mp4":
        raise ValueError("unexpected output")
