from fastapi import APIRouter, HTTPException, Query

from .broker import InvalidTaskStateError, TaskNotFoundError, broker
from .models import (
    BatchEnqueueRequest,
    BatchErrorRequest,
    BatchResultRequest,
    BatchTaskRequest,
    Task,
    TaskError,
    TaskPayload,
    TaskResult,
    TaskStatus,
)

router = APIRouter()

PUBLIC_STATUS = {
    TaskStatus.PENDING: "queued",
    TaskStatus.PROCESSING: "running",
    TaskStatus.COMPLETED: "completed",
    TaskStatus.FAILED: "failed",
    TaskStatus.CANCELLED: "cancelled",
}


def serialize_batch_task(task: Task):
    item = {"status": PUBLIC_STATUS[task.status]}
    if task.status == TaskStatus.COMPLETED:
        item["result"] = task.result
    elif task.status == TaskStatus.FAILED:
        item["error_message"] = task.result
    return item


@router.post("/enqueue")
async def enqueue_task(payload: TaskPayload):
    task = broker.enqueue(payload)
    return {"task_id": task.id, "status": PUBLIC_STATUS[task.status]}


@router.post("/enqueue/batch")
async def enqueue_tasks(payload: BatchEnqueueRequest):
    tasks = broker.enqueue_many(payload.tasks)
    return {
        "tasks": [
            {"task_id": task.id, "status": PUBLIC_STATUS[task.status]} for task in tasks
        ]
    }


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
                "status": PUBLIC_STATUS[task.status],
                "reason": "task is already finished",
            }
        )

    return response

@router.delete("/cancel/{task_id}")
async def cancel_task(task_id: str):
    task = broker.cancel(task_id)
    if not task:
        existing_task = broker.get_status(task_id)
        if not existing_task:
            raise HTTPException(status_code=404, detail="Task not found")
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Task is already finished",
                "task_id": task_id,
                "status": PUBLIC_STATUS[existing_task.status],
            },
        )
    return {"task_id": task_id, "status": "cancelled"}


def claim_task(function: str):
    task = broker.get_task(function)
    if not task:
        return {"task_id": None, "function": None, "data": None}
    return {"task_id": task.id, "function": task.function, "data": task.data}


@router.post("/tasks/claim")
async def claim_task_endpoint(function: str):
    return claim_task(function)


@router.post("/tasks/claim/batch")
async def claim_tasks(function: str, limit: int = Query(default=10, ge=1, le=100)):
    tasks = broker.get_tasks(function, limit)
    return {
        "tasks": [
            {"task_id": task.id, "function": task.function, "data": task.data}
            for task in tasks
        ]
    }


@router.get("/get_task", deprecated=True)
async def get_task(function: str):
    """Compatibility endpoint; new workers should use POST /tasks/claim."""
    return claim_task(function)


@router.post("/submit_result")
async def submit_result(result: TaskResult):
    try:
        broker.submit_result(result)
    except TaskNotFoundError:
        raise HTTPException(status_code=404, detail="Task not found") from None
    except InvalidTaskStateError as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(error),
                "task_id": error.task.id,
                "status": PUBLIC_STATUS[error.task.status],
            },
        ) from None
    return {"status": "completed", "task_id": result.task_id}


@router.post("/submit_results/batch")
async def submit_results(payload: BatchResultRequest):
    response = {"completed": [], "missing": [], "rejected": []}
    for result in payload.results:
        try:
            broker.submit_result(result)
        except TaskNotFoundError:
            response["missing"].append(result.task_id)
        except InvalidTaskStateError as error:
            response["rejected"].append(
                {
                    "task_id": error.task.id,
                    "status": PUBLIC_STATUS[error.task.status],
                    "reason": str(error),
                }
            )
        else:
            response["completed"].append(result.task_id)
    return response


@router.post("/submit_error")
async def submit_error(error: TaskError):
    try:
        broker.submit_error(error)
    except TaskNotFoundError:
        raise HTTPException(status_code=404, detail="Task not found") from None
    except InvalidTaskStateError as state_error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(state_error),
                "task_id": state_error.task.id,
                "status": PUBLIC_STATUS[state_error.task.status],
            },
        ) from None
    return {"status": "failed", "task_id": error.task_id}


@router.post("/submit_errors/batch")
async def submit_errors(payload: BatchErrorRequest):
    response = {"failed": [], "missing": [], "rejected": []}
    for error in payload.errors:
        try:
            broker.submit_error(error)
        except TaskNotFoundError:
            response["missing"].append(error.task_id)
        except InvalidTaskStateError as state_error:
            response["rejected"].append(
                {
                    "task_id": state_error.task.id,
                    "status": PUBLIC_STATUS[state_error.task.status],
                    "reason": str(state_error),
                }
            )
        else:
            response["failed"].append(error.task_id)
    return response


@router.get("/result/{task_id}")
async def get_result(task_id: str):
    task = broker.get_status(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task_id": task.id, "status": PUBLIC_STATUS[task.status], "result": task.result}


@router.post("/results/batch")
async def get_results(payload: BatchTaskRequest):
    tasks = {}
    for task_id in payload.task_ids:
        task = broker.get_status(task_id)
        tasks[task_id] = serialize_batch_task(task) if task else {"status": "missing"}
    return {"tasks": tasks}
