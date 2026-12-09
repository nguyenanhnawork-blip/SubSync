"""ffmpeg helpers: tìm binary, đọc thông số clip, tạo waveform."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from functools import lru_cache


@lru_cache(maxsize=1)
def ffmpeg_bin() -> str:
    for c in (shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if c and os.path.exists(c):
            return c
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


@lru_cache(maxsize=1)
def encoders() -> str:
    try:
        return subprocess.run([ffmpeg_bin(), "-hide_banner", "-encoders"],
                              capture_output=True, text=True).stdout
    except Exception:
        return ""


def probe(clip: str) -> dict:
    r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-i", clip], capture_output=True, text=True)
    err = r.stderr
    info = {"duration": 0.0, "width": 0, "height": 0, "fps": 25.0}
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", err)
    if m:
        info["duration"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    m = re.search(r"Video: .*?(\d{3,5})x(\d{3,5})", err)
    if m:
        info["width"], info["height"] = int(m[1]), int(m[2])
    m = re.search(r"([\d.]+) fps", err)
    if m:
        info["fps"] = float(m[1])
    info["has_audio"] = "Audio:" in err
    return info


def waveform(clip: str, per_sec: int = 100) -> list:
    import numpy as np
    sr = 8000
    raw = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", clip, "-vn", "-ac", "1", "-ar", str(sr),
                          "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    hop = sr // per_sec
    n = len(a) // hop
    if n == 0:
        return []
    peaks = np.abs(a[: n * hop]).reshape(n, hop).max(axis=1)
    peaks = peaks / max(1e-6, float(np.percentile(peaks, 99.5)))
    return [round(float(min(1.0, p)), 3) for p in peaks]


def make_thumbs(clip: str, out_dir: str, duration: float, th: int = 90) -> dict:
    """Ảnh thu nhỏ cho timeline: tối đa ~600 thumb, gom thành sheet 20x20."""
    import json
    import math
    meta_path = os.path.join(out_dir, "thumbs.json")
    if os.path.exists(meta_path):
        with open(meta_path) as f:
            return json.load(f)
    os.makedirs(out_dir, exist_ok=True)
    interval = max(1, math.ceil(duration / 600)) if duration else 2
    info = probe(clip)
    tw = int(round(th * (info["width"] or 16) / (info["height"] or 9) / 2)) * 2
    cols, rows = 20, 20
    vf = f"fps=1/{interval},scale={tw}:{th},tile={cols}x{rows}"
    base = [ffmpeg_bin(), "-v", "error", "-y"]
    tail = ["-i", clip, "-an", "-vf", vf, "-q:v", "5", os.path.join(out_dir, "sheet_%02d.jpg")]
    r = subprocess.run(base + ["-hwaccel", "videotoolbox"] + tail, capture_output=True)
    if r.returncode != 0:
        subprocess.run(base + tail, check=True, capture_output=True)
    sheets = sorted(f for f in os.listdir(out_dir) if f.startswith("sheet_"))
    meta = {"interval": interval, "w": tw, "h": th, "cols": cols, "rows": rows,
            "count": int(duration // interval) + 1, "sheets": sheets}
    with open(meta_path, "w") as f:
        json.dump(meta, f)
    return meta
