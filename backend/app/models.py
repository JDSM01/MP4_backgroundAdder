"""Pydantic models for the MP4 background swap service."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ProbeResult(BaseModel):
    """Result of probing an uploaded video file."""

    duration_seconds: float
    width: int
    height: int


class BackgroundSwapOptions(BaseModel):
    """Parameters controlling the RVM matting background replacement."""

    matting_model: Literal["mobilenetv3", "resnet50"] = Field(
        "mobilenetv3",
        description="Matting model: mobilenetv3 (fast) or resnet50 (higher quality, slower)",
    )
    downsample_ratio: float = Field(
        0.25, ge=0.05, le=1.0,
        description="Internal inference scale. 0.25 ≈ 1080p, 0.375 ≈ 720p, 1.0 = full-res.",
    )
