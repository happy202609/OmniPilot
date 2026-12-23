"""Bounded transcript-based editing tools for the study graph."""
import json
import re
import subprocess
from pathlib import Path

import av
from memory import project
from imageio_ffmpeg import get_ffmpeg_exe
from harness.registry import Empty
from harness.reflection import literal
from study_tools import register, folder, subtitle, norm

FLOW = ("transcribe", "find_highlights", "generate_edit_plan", "render_clips",
        "validate_artifact", "finish")
COUNT = r"(?<!第)(\d+|[一二两三四五六七八九十])\s*(?:个|条|段|支)"
NUM = dict(zip("一二两三四五六七八九十", [1,2,2,3,4,5,6,7,8,9,10]))
SIZES = {"9:16": (360,640), "16:9": (640,360)}


class InvalidClipRequest(ValueError):
    pass


class InsufficientFootage(ValueError):
    pass


class ArtifactMismatch(ValueError):
    pass


def requested(s):
    q = s["question"]
    return bool(s.get("parent")) or s["video"] and bool(re.search(r"剪|精彩片段|高光|短视频", q)
        and (re.search(COUNT, q) or re.search(r"竖屏|横屏|字幕烧录|加.{0,4}字幕|高光|精彩片段|多片段|9[:：]16", q)))


def constraints(q):
    m = re.search(COUNT, q.partition("剪")[2]) or re.search(COUNT, q)
    count = int(NUM.get(m[1], m[1])) if m else 2 if "多片段" in q else 1
    t = re.search(r"(\d+(?:\.\d+)?)\s*(?:秒?\s*[-~～至到—]\s*(\d+(?:\.\d+)?))?\s*秒", q)
    low, high = (float(t[1]), float(t[2] or t[1])) if t else (0.5, 60)
    if not (1 <= count <= 5 and .5 <= low <= high <= 60):
        raise InvalidClipRequest
    ratio = "9:16" if re.search("竖屏|9[:：]16", q) else "16:9" if re.search("横屏|16[:：]9", q) else "source"
    burn = "字幕" in q and not re.search("不要|不加|无需|去掉|无字幕", q)
    return dict(count=count, minimum=low, maximum=high, ratio=ratio, subtitles=burn)


def length(video):
    stream = video.streams.video[0]
    return float(stream.duration * stream.time_base if stream.duration else video.duration / av.time_base)


@register("根据字幕和时长约束筛选互不重叠的候选片段")
def find_highlights(s):
    spec = constraints(s["question"])
    with av.open(s["path"], format="mp4") as video:
        duration = round(length(video), 3)
    rows = sorted(s["results"]["transcribe"]["rows"])
    term = norm(s.get("term") or literal(s["question"]) or "")
    candidates = []
    cursor = 0
    # Split unusually long SRT cues so one cue can supply multiple fixed-length clips.
    expanded = []
    for a,b,text in rows:
        b = min(duration,b)
        first_start = a
        while a < b:
            if a > first_start and round(b-a,3) < spec["minimum"]:
                break
            stop = round(min(b, a + spec["maximum"]), 3)
            if stop <= a:
                break
            if len(expanded) >= 10000:
                raise InvalidClipRequest
            expanded.append((a,stop,text))
            a = stop
    original_rows = rows
    rows = sorted(expanded)
    for i, (start, end, text) in enumerate(rows):
        # A fixed cut may end midway through the following cue.
        if spec["minimum"] == spec["maximum"] and start < cursor < end:
            start = cursor
        if start < cursor or not text.strip() or (term != "*" and term not in norm(text)):
            continue
        limit = min(duration, start + spec["maximum"])
        j = i
        while round(end-start,3) < spec["minimum"] and j+1 < len(rows) and rows[j+1][0] < limit:
            j += 1
            end = max(end, rows[j][1])
        end = round(min(limit, end), 3)
        if round(end-start, 3) < spec["minimum"]:
            continue
        excerpt = " ".join(x[2] for x in rows[i:j+1])[:120]
        candidates.append(dict(start=start, end=end, text=excerpt))
        cursor = end
    # If splitting individual cues loses usable tails, pack contiguous speech
    # spans across cue boundaries, preserving precise fixed-duration requests.
    if (len(candidates) < spec["count"] and term in ("","*")
            and spec["minimum"] == spec["maximum"]):
        spans = []
        for a,b,text in original_rows:
            if not text.strip() or a >= duration:
                continue
            if spans and a <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], min(b,duration))
            else:
                spans.append([a,min(b,duration)])
        packed = []
        for a,b in spans:
            while len(packed) < spec["count"] and round(a+spec["minimum"],3) <= b:
                stop = round(a+spec["minimum"],3)
                excerpt = " ".join(t for x,y,t in original_rows if x<stop and y>a)
                packed.append(dict(start=a,end=stop,text=excerpt[:120]))
                a = stop
        if len(packed) >= spec["count"]:
            candidates = packed
    if len(candidates) < spec["count"]:
        raise InsufficientFootage
    if len(candidates) > 32:
        candidates = [candidates[round(i*(len(candidates)-1)/31)] for i in range(32)]
    # Honor explicit chronological requests before ranking by excerpt variety.
    if re.search(r"(?:开头|最初|最先|前面|最早|前)(?:的)?\s*(?:[一二两三四五]|\d+)\s*(?:个|段|条)",s["question"]):
        candidates = candidates[:spec["count"]]
    return dict(spec=spec, duration=duration, candidates=candidates)


class Picks(Empty):
    indices: list[int]
    titles: list[str]


def choose(data):
    items = data["candidates"]
    ranked = sorted(range(len(items)), key=lambda i: len(set(items[i]["text"])), reverse=True)
    # Prefer distinct transcript excerpts before taking a second cut from one cue.
    first = {}
    for i in ranked:
        first.setdefault(norm(items[i]["text"]), i)
    unique = list(first.values())
    seen = set(unique)
    ids = sorted((unique + [i for i in ranked if i not in seen])[:data["spec"]["count"]])
    return dict(indices=ids, titles=[items[i]["text"][:32] for i in ids])


def check(data, indices, titles):
    if (len(indices) != data["spec"]["count"] or len(set(indices)) != len(indices)
            or len(titles) != len(indices) or any(not 0 <= i < len(data["candidates"]) for i in indices)
            or any(not t.strip() or len(t) > 80 for t in titles)):
        raise InvalidClipRequest


@register("按用户主题从 find_highlights.candidates 选出 spec.count 个不同零基序号，按顺序给每段起一个80字以内标题", Picks)
def generate_edit_plan(s, indices, titles):
    data = s["results"]["find_highlights"]
    check(data, indices, titles)
    clips = []
    for n, (i, title) in enumerate(zip(indices, titles), 1):
        row = data["candidates"][i]
        clips.append(dict(id=f"clip_{n:02}", start=row["start"], end=row["end"], title=title, index=i))
    plan = dict(version=1, project_id=s["task_id"], source=s["digest"], spec=data["spec"], clips=clips)
    (folder(s)/"edit.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf8")
    return dict(plan=plan, file="edit.json")


def stamp(sec):
    minutes, ms = divmod(round(sec*1000), 60000)
    return f"{minutes//60:02}:{minutes%60:02}:{ms//1000:02},{ms%1000:03}"


def captions(rows, clip):
    blocks = []
    for a, b, text in sorted(rows):
        lo, hi = max(a, clip["start"]), min(b, clip["end"])
        if lo < hi and text.strip():
            span = stamp(lo-clip["start"]) + " --> " + stamp(hi-clip["start"])
            clean = re.sub(r"[{}<>\\]", "", " ".join(text.split()))
            blocks.append(f"{len(blocks)+1}\n{span}\n{clean}")
    return "\n\n".join(blocks) + "\n"


def render(s, clip, spec, retry=False):
    if s.get("video_client"):
        from mcp_tools.adapter import render_remote
        return render_remote(s,clip,spec,retry,captions)
    root = folder(s)
    base = clip["id"]
    size = SIZES.get(spec["ratio"])
    filters = ["scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    if size:
        w, h = size
        filters = [f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2",
                   f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2", "setsar=1"]
    if spec["subtitles"]:
        content = captions(s["results"]["transcribe"]["rows"], clip)
        (root/f"{base}.srt").write_text(content, encoding="utf8")
        filters.append(f"subtitles={base}.srt:force_style='Fontsize=16,MarginV=18'")
    # Output-side seeking runs the subtitle filter on the original timeline.
    # Keep input-side seeking for clip-relative cues even on repair.
    retry = retry and not spec["subtitles"]
    seek = ["-ss", str(clip["start"])]
    cmd = [get_ffmpeg_exe(), "-nostdin", "-v", "error", "-y", "-filter_threads", "1", "-threads", "2",
           *([] if retry else seek), "-i", str(Path(s["path"]).resolve()),
           *(seek if retry else []), "-t", str(round(clip["end"]-clip["start"],3)),
           "-map","0:v:0","-map","0:a:0?", "-vf", ",".join(filters),
           "-c:v","libx264","-threads","2","-preset","veryfast","-pix_fmt","yuv420p","-c:a","aac",
           "-movflags","+faststart", base+".mp4"]
    try:
        subprocess.run(cmd, cwd=root, timeout=120, check=True, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as exc:
        # Keep local diagnostics out of the public artifact route and SSE.
        (root/f"{base}.ffmpeg.log").write_bytes((exc.stderr or b"")[-4096:])
        import logging
        logging.getLogger(__name__).error("FFmpeg failed (%s) %s: %s",exc.returncode,base,
            (exc.stderr or b"")[-300:].decode("utf8","replace"))
        raise


@register("按已校验的 EDL 渲染片段并按需烧录字幕")
def render_clips(s):
    plan = project.current(s)
    reused = []
    for clip in plan["clips"]:
        if project.reuse(s,plan,clip):
            reused.append(clip["id"])
        else:
            render(s, clip, project.spec(plan,clip))
    return dict(count=len(plan["clips"]),reused=reused)


def inspect(root, clip, spec):
    base = clip["id"]
    with av.open(str(root/f"{base}.mp4")) as video:
        frame = next(video.decode(video=0), None)
        duration = length(video)
        tolerance = max(.12, 1.5 / float(video.streams.video[0].average_rate or 25))
        if frame is None or abs(duration - (clip["end"]-clip["start"])) > tolerance:
            raise ArtifactMismatch
        if spec["ratio"] in SIZES and (frame.width, frame.height) != SIZES[spec["ratio"]]:
            raise ArtifactMismatch
    if spec["subtitles"]:
        rows = subtitle((root/f"{base}.srt").read_text(encoding="utf8"))
        if any(b > duration+tolerance or not t for a,b,t in rows):
            raise ArtifactMismatch
    return dict(id=base, duration=round(duration,3), width=frame.width, height=frame.height)


@register("解码每个成片，检查时长、画幅及字幕时间范围")
def validate_artifact(s):
    plan = project.current(s)
    checks, files, repaired = [], [], []
    for clip in plan["clips"]:
        try:
            result = inspect(folder(s), clip, project.spec(plan,clip))
        except (ValueError, OSError):
            render(s, clip, project.spec(plan,clip), retry=True)
            repaired.append(clip["id"])
            result = inspect(folder(s), clip, project.spec(plan,clip))
        checks.append(result)
        files.append(clip["id"]+".mp4")
        if project.spec(plan,clip)["subtitles"]:
            files.append(clip["id"]+".srt")
    return dict(checks=checks, files=files, repaired=repaired)


def answer(s):
    plan = project.current(s)
    lines = ["已生成并检查以下片段（原视频时间）"]
    for c in plan["clips"]:
        lines.append(f'{c["id"]} · {c["start"]}–{c["end"]} 秒 · {c["title"]}')
    return "\n".join(lines)
