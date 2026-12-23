@echo off
setlocal
cd /d "%~dp0"
set "OMNI_VIDEO_BACKEND=mcp"
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8010
