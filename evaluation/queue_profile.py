"""Use only with a dedicated local offline worker, concurrency 2."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
from uuid import uuid4

import httpx

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8021)
    port=parser.parse_args().port
    client=httpx.Client(base_url=f"http://127.0.0.1:{port}",trust_env=False,timeout=90)
    assert client.get("/jobs/config").json()["enabled"]
    files={k:(n,(ROOT/n).read_bytes()) for k,n in [("media","demo.mp4"),("captions","demo.srt")]}
    def send(token):
        r=client.post("/study",files=files,data=dict(background=True,request_id=token,
                    question="剪三段视频，加字幕，改成竖屏"))
        r.raise_for_status()
        return r.json()
    def status(job):
        return client.get("/jobs/"+job).raise_for_status().json()["status"]
    def cancel(job):
        return client.post("/jobs/"+job+"/cancel").raise_for_status().json()["status"]
    start=time.perf_counter()
    same=uuid4().hex
    with ThreadPoolExecutor(8) as pool:
        sent=list(pool.map(send,[same]*3+[uuid4().hex for _ in range(5)]))
    ids=list(dict.fromkeys(r["id"] for r in sent))
    assert len(ids)==6 and sum(r["duplicate"] for r in sent)==2
    assert client.post("/study",files=files,data=dict(background=True,request_id=same,
                       question="剪两段")).status_code==409
    peak=0
    for _ in range(300):
        states={i:status(i) for i in ids}
        active=[i for i in ids if states[i]=="running"]
        queued=[i for i in ids if states[i]=="queued"]
        peak=max(peak,len(active))
        if active and queued:
            break
        time.sleep(.03)
    assert cancel(queued[-1])=="cancelled"
    assert cancel(active[0]) in ("cancelling","cancelled")
    for _ in range(900):
        values=[status(i) for i in ids]
        peak=max(peak,values.count("running"))
        if all(v in ("done","failed","cancelled") for v in values):
            break
        time.sleep(.08)
    assert peak<=2 and values.count("done")==4 and values.count("cancelled")==2,values
    for job,state in zip(ids,values):
        path="/jobs/"+job+"/events"
        events=client.get(path).text
        assert events==client.get(path).text
        last=json.loads([line[6:] for line in events.splitlines() if line.startswith("data: ")][-1])
        assert last["type"]==("final" if state=="done" else "cancelled")
    report=dict(requests=len(sent),unique=len(ids),duplicates=2,cancelled=2,done=4,peak_observed=peak,
                replay=len(ids),wall_seconds=round(time.perf_counter()-start,3))
    print(report)
    out=ROOT/"reports"/"queue"
    out.mkdir(exist_ok=True,parents=True)
    (out/"profile.json").write_text(json.dumps(report,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
