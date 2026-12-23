"""Local AV quality inspection. Times in seconds."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import urllib.request

from imageio_ffmpeg import get_ffmpeg_exe


def ffmpeg(*args):
    cmd = [get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-nostats", *args]
    p = subprocess.run(cmd, stderr=subprocess.PIPE, timeout=120,
                       encoding="utf8", errors="replace")
    if p.returncode:
        raise ValueError(p.stderr[-600:])
    return p.stderr


def fixture(path):
    ffmpeg("-f", "lavfi", "-i", "color=blue:s=320x240:d=6:r=25",
           "-f", "lavfi", "-i", "sine=f=440:d=6",
           "-vf", "drawbox=c=black:t=fill:enable='gte(t,2)*lt(t,4)'",
           "-af", "volume=0:enable='gte(t,3)*lt(t,5)':eval=frame",
           "-c:v", "libx264", "-c:a", "aac", "-n", str(path))


def detect(path, tool):
    if tool == "black":
        opts = ["-map", "0:v:0", "-vf", "blackdetect=d=0.5:pic_th=0.98"]
    elif tool == "silence":
        opts = ["-map", "0:a:0", "-af", "silencedetect=n=-40dB:d=0.5"]
    else:
        raise ValueError(tool)
    log = ffmpeg("-i", str(path.resolve()), *opts, "-f", "null", "-")
    events = re.findall(tool + r"_(start|end):\s*([-+0-9.eE]+)", log)
    if [k for k, v in events] != ["start", "end"] * (len(events)//2):
        raise ValueError("Unpaired events")
    return [[float(events[i][1]), float(events[i+1][1])]
            for i in range(0, len(events), 2)]


def overlap(a, b):
    return [[max(s,u), min(t,v)] for s,t in a for u,v in b if max(s,u)<min(t,v)]



