from typing import Any, Optional, List
from enum import Enum
from datetime import datetime, timezone
from pydantic import BaseModel, Field
import uuid


class TaskStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Task(BaseModel):
    id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique task identifier",
    )
    function: str = Field(..., description="Function name to execute")
    data: List[Any] = Field(default_factory=list, description="Task data payload")
    status: TaskStatus = Field(default=TaskStatus.PENDING, description="Current task status")
    result: Optional[Any] = Field(default=None, description="Task result or error message")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when task was created",
    )
    finished_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp when task entered a terminal state",
    )


class TaskPayload(BaseModel):
    function: str
    data: List[Any]


class TaskResult(BaseModel):
    task_id: str
    result: Any


class TaskError(BaseModel):
    task_id: str
    error_message: str


class BatchTaskRequest(BaseModel):
    task_ids: List[str] = Field(..., min_length=1)


class BatchEnqueueRequest(BaseModel):
    tasks: List[TaskPayload] = Field(..., min_length=1)


class BatchResultRequest(BaseModel):
    results: List[TaskResult] = Field(..., min_length=1)


class BatchErrorRequest(BaseModel):
    errors: List[TaskError] = Field(..., min_length=1)
