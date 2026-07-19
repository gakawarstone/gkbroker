# gkbroker

A simple, in-memory task broker built with FastAPI. This project provides a basic framework for creating, distributing, and monitoring tasks.

## Features

*   **Task Queue:** A simple in-memory queue for managing tasks.
*   **FastAPI Integration:** Built on the modern, fast (high-performance) web framework for building APIs with Python.
*   **Asynchronous by Design:** Leverages Python's `async` and `await` for non-blocking I/O.
*   **Simple API:** Easy-to-use endpoints for enqueuing tasks, fetching tasks for processing, submitting results, and checking task status.

## API Endpoints

### Enqueue a Task

*   **POST** `/enqueue`
*   **Payload:**
    ```json
    {
        "function": "function_name",
        "data": ["any", "data"]
    }
    ```
*   **Response:**
    ```json
    {
        "task_id": "some-uuid",
        "status": "queued"
    }
    ```

### Enqueue Tasks in a Batch

*   **POST** `/enqueue/batch`
*   All items are validated before any task is enqueued.
*   **Payload:**
    ```json
    {
        "tasks": [
            {"function": "function_name", "data": ["first"]},
            {"function": "function_name", "data": ["second"]}
        ]
    }
    ```
*   **Response:**
    ```json
    {
        "tasks": [
            {"task_id": "task-1", "status": "queued"},
            {"task_id": "task-2", "status": "queued"}
        ]
    }
    ```

### Get a Task

*   **POST** `/tasks/claim?function=function_name`
*   The legacy **GET** `/get_task?function=function_name` endpoint remains available but is deprecated.
*   **Response (Task available):**
    ```json
    {
        "task_id": "some-uuid",
        "function": "function_name",
        "data": ["any", "data"]
    }
    ```
*   **Response (No task available):**
    ```json
    {
        "task_id": null,
        "function": null,
        "data": null
    }
    ```

### Claim Tasks in a Batch

*   **POST** `/tasks/claim/batch?function=function_name&limit=10`
*   `limit` defaults to 10 and must be between 1 and 100.
*   Tasks are returned in queue order. An empty `tasks` list means none are available.
*   **Response:**
    ```json
    {
        "tasks": [
            {
                "task_id": "task-1",
                "function": "function_name",
                "data": ["any", "data"]
            }
        ]
    }
    ```

### Submit a Result

*   **POST** `/submit_result`
*   **Payload:**
    ```json
    {
        "task_id": "some-uuid",
        "result": "task result"
    }
    ```
*   **Response:**
    ```json
    {
        "status": "completed",
        "task_id": "some-uuid"
    }
    ```

### Submit Results in a Batch

*   **POST** `/submit_results/batch`
*   Each item is processed independently. Unknown IDs are reported in `missing`,
    while tasks that are not running are reported in `rejected`.
*   **Payload:**
    ```json
    {
        "results": [
            {"task_id": "task-1", "result": "first result"},
            {"task_id": "task-2", "result": "second result"}
        ]
    }
    ```
*   **Response:**
    ```json
    {
        "completed": ["task-1"],
        "missing": [],
        "rejected": [
            {
                "task_id": "task-2",
                "status": "cancelled",
                "reason": "Cannot complete task in cancelled state"
            }
        ]
    }
    ```

### Submit an Error

*   **POST** `/submit_error`
*   **Payload:**
    ```json
    {
        "task_id": "some-uuid",
        "error_message": "task failed"
    }
    ```
*   **Response:**
    ```json
    {
        "status": "failed",
        "task_id": "some-uuid"
    }
    ```

### Submit Errors in a Batch

*   **POST** `/submit_errors/batch`
*   Like batch result submission, each item has an independent outcome.
*   **Payload:**
    ```json
    {
        "errors": [
            {"task_id": "task-1", "error_message": "first failure"},
            {"task_id": "task-2", "error_message": "second failure"}
        ]
    }
    ```
*   **Response:**
    ```json
    {
        "failed": ["task-1"],
        "missing": ["task-2"],
        "rejected": []
    }
    ```

### Check Task Result

*   **GET** `/result/{task_id}`
*   **Response:**
    ```json
    {
        "task_id": "some-uuid",
        "status": "queued" | "running" | "completed" | "failed" | "cancelled",
        "result": "task result" | null
    }
    ```

### Check Batch Task Results

*   **POST** `/results/batch`
*   **Payload:**
    ```json
    {
        "task_ids": ["task-1", "task-2"]
    }
    ```
*   **Response:**
    ```json
    {
        "tasks": {
            "task-1": {"status": "completed", "result": "task result"},
            "task-2": {"status": "missing"}
        }
    }
    ```

### Cancel Batch Tasks

*   **DELETE** `/cancel/batch`
*   **Payload:**
    ```json
    {
        "task_ids": ["task-1", "task-2"]
    }
    ```
*   **Response:**
    ```json
    {
        "cancelled": ["task-1"],
        "missing": ["task-2"],
        "not_cancelled": []
    }
    ```

## How to Run

1.  **Install dependencies:**
    ```bash
    pip install -r requirements.txt
    ```
2. **Run the application:**
    ```bash
    uvicorn app.main:app --reload
    ```


## How to Use

1.  **Enqueue a task:**
    ```bash
    curl -X POST http://127.0.0.1:8000/enqueue -H "Content-Type: application/json" -d '''{"function": "my_function", "data": [1, 2, 3]}'''
    ```
2.  **Get a task (by a worker):**
    ```bash
    curl -X POST "http://127.0.0.1:8000/tasks/claim?function=my_function"
    ```
3.  **Submit a result (by a worker):**
    ```bash
    curl -X POST http://127.0.0.1:8000/submit_result -H "Content-Type: application/json" -d '''{"task_id": "your-task-id", "result": "some result"}'''
    ```
4.  **Check the result:**
    ```bash
    curl http://127.0.0.1:8000/result/your-task-id
    ```

## Deployment Limitations

Task and queue state is held in process memory. It is lost on restart and is not
shared between multiple Uvicorn workers or application instances. Run a single
worker, or replace the in-memory broker with shared durable storage before using
the service for distributed or durable workloads.
