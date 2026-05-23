"""ffmpeg / ffprobe helpers shared by the matting pipeline."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


class FFmpegError(RuntimeError):
    """Raised when an ffmpeg/ffprobe invocation fails."""


def require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise FFmpegError(
            "ffmpeg/ffprobe not found on PATH. Install it (e.g. 'brew install ffmpeg')."
        )


def probe_video(video_path: Path) -> tuple[float, int, int, float]:
    """Return (duration_seconds, width, height, fps) for a video file."""
    require_ffmpeg()
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate:format=duration",
        "-of", "json", str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe failed: {proc.stderr.strip()}")
    try:
        data = json.loads(proc.stdout)
        duration = float(data["format"]["duration"])
        stream = data["streams"][0]
        width = int(stream["width"])
        height = int(stream["height"])
        fps = _parse_fps(stream.get("avg_frame_rate", "0/1"))
        return duration, width, height, fps
    except (KeyError, IndexError, ValueError, json.JSONDecodeError) as e:
        raise FFmpegError(f"Could not parse ffprobe output: {e}")


def _parse_fps(value: str) -> float:
    """Parse ffprobe's fractional fps like '30000/1001' into a float."""
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            n, d = float(num), float(den)
            return n / d if d else 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0
