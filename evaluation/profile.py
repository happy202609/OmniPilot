"""Profile repeated in-process FastAPI calls after warm-up."""
import cProfile
import json
import os
import platform
from collections import defaultdict
from math import ceil
from statistics import median
from fastapi.testclient import TestClient
from .dataset import ROOT
from .runner import post


def main():
    os.environ["OMNI_OFFLINE"]="1"
    import main as api
    from time import perf_counter
    folder=ROOT/"reports"/"profile"
    folder.mkdir(parents=True,exist_ok=True)
    stats=defaultdict(list)
    profiler=cProfile.Profile()
    with TestClient(api.app) as client:
        def request():
            rows=post(client,"/run",{"question":"黑屏与静音同时"})
            if rows[-1].get("results",{}).get("overlap") is None:
                raise RuntimeError(rows[-1].get("error","missing overlap"))
            return rows
        request()
        for _ in range(20):
            start=perf_counter()
            events=request()
            stats["request"].append((perf_counter()-start)*1000)
            for e in events:
                if e["type"]=="tool":
                    stats[e["tool"]+"."+e["cache"]].append(e["ms"])
        profiler.runcall(request)
    profiler.dump_stats(str(folder/"request.stats"))
    data={key:dict(n=len(a),p50_ms=round(median(a),2),p95_ms=round(sorted(a)[ceil(.95*len(a))-1],2))
          for key,a in stats.items()}
    data.update(python=platform.python_version(),postgres=bool(api.DB),redis=api.cache is not None)
    (folder/"timing.json").write_text(json.dumps(data,indent=2),encoding="utf8")
    print(data)


if __name__=="__main__":
    main()
