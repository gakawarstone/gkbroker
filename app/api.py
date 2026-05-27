from fastapi import APIRouter, HTTPException
from .broker import broker
from .models import BatchTaskRequest, Task, TaskPayload, TaskResult, TaskError, TaskStatus

router = APIRouter()

BATCH_STATUS = {
    TaskStatus.PENDING: "queued",
    TaskStatus.PROCESSING: "running",
    TaskStatus.COMPLETED: "completed",
    TaskStatus.FAILED: "failed",
    TaskStatus.CANCELLED: "cancelled",
}


def serialize_batch_task(task: Task):
    item = {"status": BATCH_STATUS[task.status]}
    if task.status == TaskStatus.COMPLETED:
        item["result"] = task.result
    elif task.status == TaskStatus.FAILED:
        item["error_message"] = task.result
    return item


@router.post("/enqueue")
async def enqueue_task(payload: TaskPayload):
    task = broker.enqueue(payload)
    return {"task_id": task.id, "status": task.status}

@router.delete("/cancel/batch")
async def cancel_tasks(payload: BatchTaskRequest):
    response = {"cancelled": [], "missing": [], "not_cancelled": []}

    for task_id in payload.task_ids:
        task = broker.get_status(task_id)
        if not task:
            response["missing"].append(task_id)
            continue

        if task.status == TaskStatus.CANCELLED:
            response["cancelled"].append(task_id)
            continue

        cancelled = broker.cancel(task_id)
        if cancelled:
            response["cancelled"].append(task_id)
            continue

        response["not_cancelled"].append(
            {
                "task_id": task_id,
                "status": BATCH_STATUS[task.status],
                "reason": "task is already finished",
            }
        )

    return response

@router.delete("/cancel/{task_id}")
async def cancel_task(task_id: str):
    task = broker.cancel(task_id)
    if not task:
        # Check if it exists but can't be cancelled
        existing_task = broker.get_status(task_id)
        if not existing_task:
            raise HTTPException(status_code=404, detail="Task not found")
        return {
            "error": "Task already acknowledged",
            "task_id": task_id,
            "status": existing_task.status,
        }
    return {"task_id": task_id, "status": "cancelled"}

@router.get("/get_task")
async def get_task(function: str):
    task = broker.get_task(function)
    if not task:
        return {"task_id": None, "function": None, "data": None}
    return {"task_id": task.id, "function": task.function, "data": task.data}

@router.post("/submit_result")
async def submit_result(result: TaskResult):
    success = broker.submit_result(result)
    if not success:
        raise HTTPException(status_code=404, detail="Invalid task_id")
    return {"status": "completed", "task_id": result.task_id}

@router.post("/submit_error")
async def submit_error(error: TaskError):
    success = broker.submit_error(error)
    if not success:
        raise HTTPException(status_code=404, detail="Invalid task_id")
    return {"status": "failed", "task_id": error.task_id}

@router.get("/result/{task_id}")
async def get_result(task_id: str):
    task = broker.get_status(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task_id": task.id, "status": task.status, "result": task.result}

@router.post("/results/batch")
async def get_results(payload: BatchTaskRequest):
    tasks = {}
    for task_id in payload.task_ids:
        task = broker.get_status(task_id)
        tasks[task_id] = serialize_batch_task(task) if task else {"status": "missing"}
    return {"tasks": tasks}
