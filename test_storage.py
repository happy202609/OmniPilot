import json
from uuid import uuid4
import numpy as np
import pytest
from fastapi.testclient import TestClient
import main
import retrieval as r

client = TestClient(main.app)


def ask(text,term):
    resp = client.post("/study",data={"question":"检索","hybrid":"true","keyword":term},
                       files={"document":("reference.txt",text.encode())})
    rows = [json.loads(x[6:]) for x in resp.text.splitlines() if x.startswith("data: ")]
    assert rows[-1]["type"]=="final",rows[-1]
    assert client.get("/traces/"+rows[-1]["trace_id"]).json()==rows
    return rows[-1]["evidence"]


def test_storage(monkeypatch):
    def fake(texts):
        return np.array([[1 if "网络" in t else -1]+[0]*511 for t in texts],dtype=float)
    monkeypatch.setattr(r,"encode",fake)
    monkeypatch.setattr(r,"VERSION","unittest-"+uuid4().hex)
    text="神经网络的训练方法\n汽车在道路上行驶"
    a=ask(text,"怎么训练神经网络")
    b=ask(text,"怎么训练神经网络")
    assert a["references"]==b["references"]==["神经网络的训练方法"]
    if main.cache is not None:
        assert (a["cache"],b["cache"])==("miss","hit")
    if main.DB:
        assert a["backend"]=="pgvector" and not a["index_reused"]
        assert ask(text,"网络")["index_reused"]
    assert not ask("无关材料","怎么训练神经网络")["references"]


@pytest.mark.skipif(not (r.MODEL/"model_quantized.onnx").exists(), reason="BGE weights absent")
def test_real_bge():
    a=ask("神经网络的训练方法\n汽车在道路上行驶","怎么训练神经网络")
    assert a["references"]==["神经网络的训练方法"]
    assert a["matches"][0]["exact"] is False
    print(a)


def test_health():
    result=client.get("/health/storage").json()
    assert result["redis"]==("ok" if main.cache is not None else "disabled")
    assert result["postgres"]==("ok" if main.DB else "disabled")

