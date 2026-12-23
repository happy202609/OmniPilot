"""Local settings. Existing process variables have priority."""
import os
from pathlib import Path


def load_settings():
    path = Path(__file__).with_name(".env")
    if not path.exists():
        return
    keys = {"OMNI_VIDEO_BACKEND","MODEL_KEY","MODEL_NAME","CHAT_URL","REDIS_URL","DATABASE_URL","VISION_KEY","VISION_MODEL","VISION_URL","WHISPER_MODEL","BGE_DIR"}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.partition("=")
        if key.strip() in keys and value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip("'").strip('"'))


    # Accept DeepSeek's base URL as well as the full endpoint.
    base = os.getenv("CHAT_URL","").rstrip("/")
    if base in ("https://api.deepseek.com", "https://api.deepseek.com/v1"):
        os.environ["CHAT_URL"] = base + "/chat/completions"
