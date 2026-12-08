from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field


class ModelVersionCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    architecture: str = Field(
        default="conv_autoencoder",
        pattern="^(conv_autoencoder|conv_lstm_autoencoder|future_frame_ae)$",
    )
    version: str = Field(min_length=1, max_length=32)
    checkpoint_key: Optional[str] = None
    onnx_key: Optional[str] = None
    status: str = Field(default="ready", pattern="^(not_trained|training|ready|archived)$")
    is_active: bool = False
    training_dataset: Optional[str] = None
    input_size: int = Field(default=64, ge=32, le=256)
    metrics: Optional[Dict[str, Any]] = None
    config: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    architecture: str
    version: str
    checkpoint_key: Optional[str] = None
    onnx_key: Optional[str] = None
    status: str
    is_active: bool
    training_dataset: Optional[str] = None
    input_size: int
    metrics: Optional[Dict[str, Any]] = None
    config: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None
    created_at: datetime
