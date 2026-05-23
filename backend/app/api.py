"""API routes for the MP4 background-swap service."""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

from app.engine.ffmpeg_utils import FFmpegError, probe_video
from app.engine.matting import MattingError, swap_background
from app.models import BackgroundSwapOptions, ProbeResult

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_VIDEO_SIZE = 500 * 1024 * 1024   # 500 MB
MAX_IMAGE_SIZE = 25 * 1024 * 1024    # 25 MB
ALLOWED_VIDEO = {".mp4", ".mov", ".m4v"}
ALLOWED_IMAGE = {".png", ".jpg", ".jpeg", ".webp"}


def _ext(name: str) -> str:
    return Path(name).suffix.lower()


async def _save_upload(file: UploadFile, dest: Path, max_size: int) -> None:
    size = 0
    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > max_size:
                raise HTTPException(413, f"File '{file.filename}' exceeds {max_size // (1024 * 1024)} MB")
            out.write(chunk)


@router.post("/probe")
async def probe(file: UploadFile = File(...)) -> ProbeResult:
    """Return the duration and resolution of an uploaded video."""
    if _ext(file.filename or "") not in ALLOWED_VIDEO:
        raise HTTPException(400, f"Unsupported video format. Allowed: {sorted(ALLOWED_VIDEO)}")

    workdir = Path(tempfile.mkdtemp(prefix="probe_"))
    try:
        video_path = workdir / f"input{_ext(file.filename or '.mp4')}"
        await _save_upload(file, video_path, MAX_VIDEO_SIZE)
        try:
            duration, width, height, _fps = probe_video(video_path)
        except FFmpegError as e:
            raise HTTPException(400, str(e))
        return ProbeResult(duration_seconds=duration, width=width, height=height)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


@router.post("/build")
async def build(
    video_file: UploadFile = File(...),
    background_file: UploadFile = File(...),
    matting_model: str = Form("mobilenetv3"),
    downsample_ratio: float = Form(0.25),
    output_name: Optional[str] = Form(None),
):
    """Replace `video_file`'s background with `background_file` using RVM matting."""
    if _ext(video_file.filename or "") not in ALLOWED_VIDEO:
        raise HTTPException(400, f"Unsupported video format. Allowed: {sorted(ALLOWED_VIDEO)}")
    if _ext(background_file.filename or "") not in ALLOWED_IMAGE:
        raise HTTPException(400, f"Unsupported image format. Allowed: {sorted(ALLOWED_IMAGE)}")

    try:
        opts = BackgroundSwapOptions(
            matting_model=matting_model,
            downsample_ratio=downsample_ratio,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))

    workdir = Path(tempfile.mkdtemp(prefix="bgswap_"))
    try:
        video_path = workdir / f"input{_ext(video_file.filename or '.mp4')}"
        await _save_upload(video_file, video_path, MAX_VIDEO_SIZE)

        bg_path = workdir / f"background{_ext(background_file.filename or '.png')}"
        await _save_upload(background_file, bg_path, MAX_IMAGE_SIZE)

        out_name = (output_name or "output").strip() or "output"
        if not out_name.lower().endswith(".mp4"):
            out_name += ".mp4"
        output_path = workdir / out_name

        try:
            swap_background(
                video_path,
                bg_path,
                output_path,
                model_name=opts.matting_model,
                downsample_ratio=opts.downsample_ratio,
            )
        except (FFmpegError, MattingError, ValueError) as e:
            raise HTTPException(400, str(e))

        return FileResponse(
            output_path,
            media_type="video/mp4",
            filename=out_name,
            background=BackgroundTask(shutil.rmtree, workdir, True),
        )
    except HTTPException:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(workdir, ignore_errors=True)
        logger.exception("Build failed")
        return JSONResponse({"detail": f"Internal error: {e}"}, status_code=500)
