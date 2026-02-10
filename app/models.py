"""
Request/response models and persisted request records.
"""
from datetime import datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, HttpUrl, Field


class RequestMode(str, Enum):
    SYNC = "sync"
    ASYNC = "async"


class SyncInput(BaseModel):
    """Input for POST /sync."""
    payload: dict[str, Any] = Field(default_factory=dict, description="Arbitrary JSON payload")


class AsyncInput(BaseModel):
    """Input for POST /async."""
    payload: dict[str, Any] = Field(default_factory=dict)
    callback_url: HttpUrl = Field(..., description="URL to POST result when work is done")


class SyncResponse(BaseModel):
    """Response from POST /sync."""
    request_id: str
    result: dict[str, Any]


class AsyncAckResponse(BaseModel):
    """Immediate response from POST /async."""
    request_id: str
    status: str = "accepted"
    message: str = "Work queued; result will be sent to callback_url"


class RequestRecord(BaseModel):
    """Persisted record for GET /requests and GET /requests/{id}."""
    id: str
    mode: RequestMode
    created_at: datetime
    # Sync: completed_at set when response sent
    # Async: completed_at set when work finished; callback_at set when callback succeeded
    completed_at: datetime | None = None
    callback_at: datetime | None = None
    callback_url: str | None = None
    callback_attempts: int = 0
    callback_status: str | None = None  # "pending" | "delivered" | "failed"
    result: dict[str, Any] | None = None
    error: str | None = None
