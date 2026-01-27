from typing import Any
from typing import Dict, Optional, List
import uuid
from collections import deque
from enum import Enum

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI()

# Consolidated storage - single dictionary for all tasks
tasks: Dict[str, "Task"] = {}

# Function-specific queues using deques for O(1) operations
function_queues: Dict[str, deque] = {}  # function_name -> deque of task_ids


# Models


class TaskStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Task(BaseModel):
    id: str = Field(..., description="Unique task identifier")
    function: str = Field(..., description="Function name to execute")
    data: List[Any] = Field(default_factory=list, description="Task data payload")
    status: TaskStatus = Field(
        default=TaskStatus.PENDING, description="Current task status"
    )
    result: Optional[str] = Field(
        default=None, description="Task result or error message"
    )


class TaskPayload(BaseModel):
    function: str
    data: list[Any]


class TaskResult(BaseModel):
    task_id: str
    result: str


class TaskError(BaseModel):
    task_id: str
    error_message: str


# Enqueue a new task
@app.post("/enqueue")
async def enqueue_task(payload: TaskPayload):
    task_id = str(uuid.uuid4())

    # Create task instance
    task = Task(id=task_id, function=payload.function, data=payload.data)
    tasks[task_id] = task

    # Add to function-specific queue
    if payload.function not in function_queues:
        function_queues[payload.function] = deque()
    function_queues[payload.function].append(task_id)

    return {"task_id": task_id, "status": "pending"}


# Cancel a task if not yet acknowledged (still in queue)
@app.delete("/cancel/{task_id}")
async def cancel_task(task_id: str):
    if task_id not in tasks:
        return {"error": "Task not found"}

    task = tasks[task_id]

    # Only cancel if still pending (in queue)
    if task.status == TaskStatus.PENDING:
        # Remove from function queue
        if (
            task.function in function_queues
            and task_id in function_queues[task.function]
        ):
            function_queues[task.function].remove(task_id)

        # Single deletion from tasks dict
        del tasks[task_id]

        return {"task_id": task_id, "status": "cancelled"}

    # If already being processed or completed
    else:
        return {
            "error": "Task already acknowledged",
            "task_id": task_id,
            "status": task.status.value,
        }


# Worker fetches next pending task
@app.get("/get_task")
async def get_task(function: str):
    # Check if function exists and has pending tasks
    if function not in function_queues or not function_queues[function]:
        return {"task_id": None, "function": None, "data": None}

    # O(1) retrieval
    task_id = function_queues[function].popleft()
    task = tasks[task_id]
    task.status = TaskStatus.PROCESSING

    return {"task_id": task.id, "function": task.function, "data": task.data}


# Worker submits result
@app.post("/submit_result")
async def submit_result(result: TaskResult):
    if result.task_id not in tasks:
        return {"error": "Invalid task_id"}

    task = tasks[result.task_id]
    task.result = result.result
    task.status = TaskStatus.COMPLETED
    return {"status": "completed", "task_id": result.task_id}


# Worker submits error
@app.post("/submit_error")
async def submit_error(error: TaskError):
    if error.task_id not in tasks:
        return {"error": "Invalid task_id"}

    task = tasks[error.task_id]
    task.result = error.error_message
    task.status = TaskStatus.FAILED
    return {"status": "failed", "task_id": error.task_id}


# Client checks task result
@app.get("/result/{task_id}")
async def get_result(task_id: str):
    if task_id not in tasks:
        return {"error": "Task not found"}

    task = tasks[task_id]
    return {"task_id": task.id, "status": task.status.value, "result": task.result}
