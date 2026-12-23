"""Compare identical local and MCP quality checks. Bypass Redis and LLM."""
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from tempfile import TemporaryDirectory

from mcp_tools.client import VideoClient
import media


def main():
    root=Path(__file__).resolve().parents[1]
    path=root/"demo.mp4"
    times=[]
    with TemporaryDirectory() as tmp:
        start=perf_counter()
        c=VideoClient(dict(task_id="1"*32,path=path),tmp)
        try:
            catalog=sorted(c.discover())
            setup=(perf_counter()-start)*1000
            for kind in ["black","silence"]*3:
                t=perf_counter()
                expected=media.detect(path,kind)
                direct=(perf_counter()-t)*1000
                actual=c.call("inspect_video",kind=kind)["intervals"]
                times.append(dict(kind=kind,local_ms=round(direct,2),mcp_ms=c.calls[-1]["ms"],
                                  equal=expected==actual))
        finally:
            c.close()
    report=dict(tools=catalog,setup_ms=round(setup,2),calls=times,
                local_median_ms=median(x["local_ms"] for x in times),
                mcp_median_ms=median(x["mcp_ms"] for x in times))
    out=root/"reports"/"mcp"
    out.mkdir(exist_ok=True,parents=True)
    (out/"profile.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(report)
    return int(not all(x["equal"] for x in times))


if __name__=="__main__":
    raise SystemExit(main())
