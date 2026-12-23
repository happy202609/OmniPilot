"""Run locally against a configured test database. No model API or uploads."""
import os
os.environ["OMNI_OFFLINE"]="1"
import json
from uuid import uuid4
from time import perf_counter
from pathlib import Path
import main
from fastapi.testclient import TestClient

client = TestClient(main.app)


def run(files, keyword):
    start=perf_counter()
    response=client.post("/study",files=files,data={"question":"检索","keyword":keyword,"hybrid":"true"})
    events=[json.loads(x[6:]) for x in response.text.splitlines() if x.startswith("data: ")]
    assert events[-1]["type"]=="final",events[-1]
    return dict(ms=round((perf_counter()-start)*1000,1),
                tools={x["tool"]:x["cache"] for x in events if x["type"]=="tool"},
                evidence=events[-1]["evidence"])


if __name__=="__main__":
    print(client.get("/health/storage").json())
    docs = {"document":("notes.txt",("神经网络的训练方法\n汽车在道路上行驶\n"+uuid4().hex).encode())}
    for keyword in ("怎么训练神经网络","怎么训练神经网络","神经网络"):
        print(run(docs,keyword))
    for _ in range(2):
        print(run({"media":("speech.wav",Path("speech.wav").read_bytes())},"machine learning"))

