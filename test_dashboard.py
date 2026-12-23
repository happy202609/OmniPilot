import json
import pytest
from fastapi.testclient import TestClient
import dashboard
import main


@pytest.fixture()
def client(monkeypatch,tmp_path):
    monkeypatch.setattr(dashboard,"REPORTS",tmp_path)
    return TestClient(main.app)


def test_list_and_read(client,tmp_path):
    assert client.get("/api/reports").json()==[]
    data = dict(metrics={"passed":"1/1"}, cases=[])
    for folder in [tmp_path,tmp_path/"v2"]:
        folder.mkdir(exist_ok=True)
        (folder/"evaluation.json").write_text(json.dumps(data))
    assert set(client.get("/api/reports").json())=={"default","v2"}
    assert client.get("/api/reports/v2").json()==data
    assert client.get("/api/reports/default").json()==data
    assert client.get("/api/reports/.env").status_code==404
    assert "/dashboard" in client.get("/").text
    assert "OmniPilot" in client.get("/dashboard").text


def test_invalid_snapshot(client,tmp_path):
    (tmp_path/"evaluation.json").write_text("{")
    assert client.get("/api/reports/default").status_code==422
    assert client.get("/api/reports/missing").status_code==404
