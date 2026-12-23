import subprocess
from imageio_ffmpeg import get_ffmpeg_exe
from .trajectory import inspect, term_ok

INTERVALS = {"black": [2, 4], "silence": [3, 5], "overlap": [3, 4]}
CAPTIONS = {0: "蓝色测试画面，提示音播放。", 2: "黑屏测试，期间提示音停止。",
            4: "蓝色画面恢复，提示音再次响起。"}


def pixel(raw, color):
    rgb = subprocess.check_output([get_ffmpeg_exe(), "-v", "error", "-i", "pipe:0",
        "-vf", "scale=1:1", "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
        input=raw, timeout=15)
    r, g, b = rgb
    return max(r, g) < 25 and (b > 220 if color == "blue" else b < 25)


def evidence(case, end):
    if "input" not in case:
        names = (["black"] if case.get("resume") else []) + case["tools"]
        results = end["results"]
        if set(results) != set(names) or set(end["evidence"]) != set(names):
            return False
        for name in names:
            target = INTERVALS[names[-2] if name == "longest" else name]
            if len(results[name]) != 1 or len(results[name][0]) != 2 or not all(
                abs(x - y) <= 0.08 for x, y in zip(results[name][0], target)):
                return False
        return True
    data = end["evidence"]
    if not term_ok(case,data["term"]) or data["references"] != case.get("refs", []):
        return False
    if "phrase" in case:
        return any(case["phrase"] in t.lower() and 0 <= a < b <= 7.5 for a,b,t in data["hits"])
    return data["hits"] == [[a, a+2, CAPTIONS[a]] for a in case.get("times", [])]


def artifacts(case, rows, client):
    end = rows[-1]
    outputs = {r["tool"]: r["output"] for r in rows if r["type"] == "tool"}
    files = {}
    for name, url in end["files"].items():
        if url != f"/artifacts/{end['task_id']}/{name}":
            return False
        response = client.get(url)
        response.raise_for_status()
        files[name] = response.content
    expected = {"notes.md"}
    if "frame" in case["tools"]:
        expected.add("frame.jpg")
        if outputs["frame"]["time"] != case["times"][case.get("index",0)]+1 or not pixel(files["frame.jpg"], case["color"]):
            return False
    if "clip" in case["tools"]:
        expected.add("clip.mp4")
        clip = outputs["clip"]
        start = case["times"][case.get("index",0)]
        if (clip["start"], clip["end"]) != (start, start+2) or files["clip.mp4"][4:8] != b"ftyp":
            return False
    notes = files["notes.md"].decode()
    data = end["evidence"]
    lines = data["references"] + [row[2] for row in data["hits"]]
    answer = "离线摘录" if lines else "未找到"
    return (set(files) == expected and (bool(end["answer"].strip()) if case.get("online") else end["answer"].startswith(answer))
            and end["answer"] in notes and all(line in notes for line in lines))


def score(case, rows, client):
    end = rows[-1]
    checks = inspect(case, rows)
    checks["terminal"] = (end["type"] == "error" and end["error"] == case["error"]
                          if "error" in case else end["type"] == "final")
    replay = client.get("/traces/" + end["trace_id"])
    # /run adds persistence status after writing the last event.
    checks["replay"] = replay.status_code == 200 and replay.json() == [
        {k:v for k,v in row.items() if k != "postgres"} for row in rows]
    if not case.get("error"):
        checks["evidence"] = checks["terminal"] and evidence(case, end)
        if "input" in case:
            checks["artifacts"] = checks["terminal"] and artifacts(case, rows, client)
    return checks
