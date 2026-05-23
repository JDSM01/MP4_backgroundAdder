"""Robust Video Matting (RVM) background-swap pipeline.

Runs the RVM ONNX model frame-by-frame on CPU, composites the foreground
over a still background image, and re-encodes to H.264 with the original
audio (via a single ffmpeg subprocess fed raw BGR24 frames over stdin).

Model files are downloaded lazily into ~/.cache/mp4_bg_swap/models/ on
first use.
"""

from __future__ import annotations

import logging
import os
import subprocess
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from app.engine.ffmpeg_utils import FFmpegError, probe_video, require_ffmpeg

logger = logging.getLogger(__name__)


class MattingError(RuntimeError):
    """Raised when the matting pipeline can't produce an output."""


_MODEL_URLS = {
    "mobilenetv3": "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx",
    "resnet50":    "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_resnet50_fp32.onnx",
}

_CACHE_DIR = Path(os.environ.get("MP4_BG_SWAP_CACHE", str(Path.home() / ".cache" / "mp4_bg_swap"))) / "models"


def _ensure_model(name: str) -> Path:
    """Download the requested RVM ONNX model if not already cached."""
    if name not in _MODEL_URLS:
        raise MattingError(f"Unknown model '{name}'. Choices: {sorted(_MODEL_URLS)}")
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    dest = _CACHE_DIR / f"rvm_{name}_fp32.onnx"
    if dest.exists() and dest.stat().st_size > 1024:
        return dest
    url = _MODEL_URLS[name]
    logger.info("Downloading RVM model '%s' from %s ...", name, url)
    tmp = dest.with_suffix(".onnx.partial")
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, tmp.open("wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        tmp.replace(dest)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise MattingError(f"Failed to download model: {e}")
    logger.info("Model saved to %s (%.1f MB)", dest, dest.stat().st_size / 1024 / 1024)
    return dest


def _prepare_background(bg_path: Path, width: int, height: int) -> np.ndarray:
    """Load `bg_path`, scale to cover (width, height), center-crop, return RGB float32 in [0,1]."""
    bg = cv2.imread(str(bg_path), cv2.IMREAD_COLOR)
    if bg is None:
        raise MattingError(f"Could not read background image: {bg_path}")
    bg = cv2.cvtColor(bg, cv2.COLOR_BGR2RGB)
    bh, bw = bg.shape[:2]
    scale = max(width / bw, height / bh)
    new_w, new_h = int(round(bw * scale)), int(round(bh * scale))
    bg = cv2.resize(bg, (new_w, new_h), interpolation=cv2.INTER_AREA)
    x0 = max((new_w - width) // 2, 0)
    y0 = max((new_h - height) // 2, 0)
    bg = bg[y0:y0 + height, x0:x0 + width]
    return bg.astype(np.float32) / 255.0


def _start_ffmpeg_writer(
    width: int, height: int, fps: float, audio_src: Path, output_path: Path
) -> subprocess.Popen:
    """Spawn ffmpeg reading raw BGR24 from stdin and muxing in `audio_src`'s audio."""
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "bgr24",
        "-r", f"{fps:.6f}",
        "-i", "-",
        "-i", str(audio_src),
        "-map", "0:v:0", "-map", "1:a:0?",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(output_path),
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def swap_background(
    video_path: Path,
    background_path: Path,
    output_path: Path,
    model_name: str = "mobilenetv3",
    downsample_ratio: float = 0.25,
) -> None:
    """Replace the background of `video_path` using RVM matting + `background_path`."""
    require_ffmpeg()
    model_path = _ensure_model(model_name)

    duration, width, height, fps = probe_video(video_path)
    if fps <= 0:
        fps = 30.0
    logger.info("Input: %sx%s @ %.2f fps, %.2fs", width, height, fps, duration)

    bg_float = _prepare_background(background_path, width, height)

    providers = ["CPUExecutionProvider"]
    sess = ort.InferenceSession(str(model_path), providers=providers)

    rec = [np.zeros([1, 1, 1, 1], dtype=np.float32) for _ in range(4)]
    ds = np.asarray([float(downsample_ratio)], dtype=np.float32)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise MattingError(f"OpenCV could not open video: {video_path}")

    proc = _start_ffmpeg_writer(width, height, fps, video_path, output_path)
    assert proc.stdin is not None
    frames = 0
    try:
        while True:
            ok, frame_bgr = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            src = np.transpose(rgb, (2, 0, 1))[None]  # (1, 3, H, W)
            fgr, pha, *rec = sess.run(
                None,
                {"src": src, "r1i": rec[0], "r2i": rec[1], "r3i": rec[2], "r4i": rec[3], "downsample_ratio": ds},
            )
            fgr_hwc = np.transpose(fgr[0], (1, 2, 0))           # (H, W, 3)
            alpha = pha[0, 0][..., None]                        # (H, W, 1)
            comp = fgr_hwc * alpha + bg_float * (1.0 - alpha)
            out = (comp * 255.0).clip(0, 255).astype(np.uint8)
            proc.stdin.write(cv2.cvtColor(out, cv2.COLOR_RGB2BGR).tobytes())
            frames += 1
            if frames % 60 == 0:
                logger.info("Processed %d frames", frames)
    finally:
        cap.release()
        try:
            proc.stdin.close()
        except Exception:
            pass
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait()
        if rc != 0:
            raise FFmpegError(f"ffmpeg writer failed (rc={rc}): {stderr.strip()[-1000:]}")
    logger.info("Done. Wrote %d frames to %s", frames, output_path)
