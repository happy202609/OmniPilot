"""Read-only view of local benchmark snapshots. No arbitrary path parameters."""
import json
import re
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"


def snapshots():
    for file in [REPORTS/"evaluation.json", *REPORTS.glob("*/evaluation.json")]:
        key = "default" if file.parent == REPORTS else file.parent.name
        if file.parent != REPORTS and key == "default":
            continue
        if not re.fullmatch(r"[\w.-]{1,80}",key) or not file.is_file():
            continue
        if not file.resolve().is_relative_to(REPORTS.resolve()):
            continue
        yield key, file


def mount(app):
    @app.get("/dashboard")
    def page():
        return FileResponse(ROOT/"dashboard.html",headers={"Cache-Control":"no-store"})

    @app.get("/api/reports")
    def reports():
        return [k for k,_ in sorted(snapshots(), key=lambda x:x[1].stat().st_mtime, reverse=True)]

    @app.get("/api/reports/{name}")
    def report(name: str):
        file = dict(snapshots()).get(name)
        if not file:
            raise HTTPException(404,"未知评测版本")
        try:
            data = json.loads(file.read_text(encoding="utf-8-sig"))
            if not isinstance(data,dict) or not isinstance(data.get("cases"),list) or not data.get("metrics"):
                raise ValueError()
            return data
        except (ValueError,OSError):
            raise HTTPException(422,"报告尚未写完或格式错误")

    @app.get("/dashboard/creation")
    def creation_page():
        return FileResponse(ROOT/"creation_dashboard.html",headers={"Cache-Control":"no-store"})

    @app.get("/api/creation-report")
    def creation_report():
        file = REPORTS/"creation"/"creation.json"
        if not file.resolve().is_relative_to(REPORTS.resolve()) or not file.is_file():
            raise HTTPException(404, "请先运行 python -m evaluation.creation")
        return FileResponse(file,media_type="application/json",headers={"Cache-Control":"no-store"})
