"""Task-scoped MCP server. stdout is reserved for the stdio protocol."""
import os
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

import creation
import media
import study_tools

app = FastMCP("OmniPilot Video", log_level="WARNING")
Seconds = Annotated[float, Field(ge=0, le=86400, allow_inf_nan=False)]
Slot = Annotated[int, Field(ge=1, le=5)]
Ratio = Literal["source", "16:9", "9:16"]


def state(start, end):
    if not start < end:
        raise ValueError("invalid range")
    return dict(path=os.environ["OMNI_INPUT"], task_id=os.environ["OMNI_TASK"],
                results={"search":{"hits":[[start,end,""]]}})


@app.tool()
def extract_frames(start: Seconds, end: Seconds) -> dict[str, object]:
    """Extract a midpoint JPEG from an evidence interval."""
    return study_tools.frame(state(start,end),0)


@app.tool()
def clip_video(start: Seconds, end: Seconds) -> dict[str, object]:
    """Export a single MP4 from an evidence interval, capped at 60 seconds."""
    return study_tools.clip(state(start,end),0)


@app.tool()
def inspect_video(kind: Literal["black","silence"]) -> dict[str, object]:
    """Detect black frames or silence, returning intervals in seconds."""
    return {"intervals":media.detect(Path(os.environ["OMNI_INPUT"]),kind)}


def encode(slot, start, end, ratio, retry, srt=None):
    s = state(start,end)
    if not .499 <= end-start <= 60.001:
        raise ValueError("invalid duration")
    rows = []
    if srt is not None:
        for a,b,text in study_tools.subtitle(srt):
            if b > end-start+.001:
                raise ValueError("cue outside clip")
            rows.append([a+start,b+start,text])
    s["results"]["transcribe"] = {"rows":rows}
    clip = dict(id=f"clip_{slot:02}",start=start,end=end)
    spec = dict(ratio=ratio,subtitles=srt is not None)
    creation.render(s,clip,spec,retry=retry)
    return {"file":clip["id"]+".mp4"}


@app.tool()
def render_clip(slot: Slot, start: Seconds, end: Seconds, ratio: Ratio, retry: bool=False) -> dict[str, object]:
    """Render one EDL slot with aspect-ratio conversion."""
    return encode(slot,start,end,ratio,retry)


@app.tool()
def add_subtitles(slot: Slot, start: Seconds, end: Seconds, ratio: Ratio,
                  srt: Annotated[str,Field(min_length=1,max_length=256000)], retry: bool=False) -> dict[str, object]:
    """Burn clip-relative SRT cues and render the selected source interval."""
    return encode(slot,start,end,ratio,retry,srt)


if __name__ == "__main__":
    study_tools.OUTPUT = Path(os.environ["OMNI_OUTPUT"])
    app.run(transport="stdio")
