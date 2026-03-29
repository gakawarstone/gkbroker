# Code Quality Review

## Findings

1. **High – Cleanup job ignores cancellation** (`app/tasks.py:6-29`)
   - The background cleanup loop catches every `Exception`, including `asyncio.CancelledError`, then sleeps forever. The lifespan shutdown path cancels and awaits this task (`app/main.py:7-17`), but the cancellation signal is swallowed, so the server hangs during shutdown or reload. Re-raise `CancelledError` (or narrow the except clause) and log unexpected failures.

2. **High – Result/Error endpoints ignore state machine** (`app/broker.py:43-58`)
   - `submit_result` and `submit_error` unconditionally change status/results. Any client can mark a task as completed/failed even if it is still pending, and repeated calls can mutate a completed task. Require the task to be `PROCESSING`, ignore duplicates, and record finish timestamps to prevent replay.

3. **Medium – Worker API docs contradict implementation** (`app/api.py:27-32`, `README.md:32-103`)
   - The `/get_task` endpoint requires a `function` query parameter, but the README and curl examples omit it, so workers following the docs receive HTTP 422 errors. Either supply a default implementation that matches the docs or update both docs and API error handling to reflect the required parameter.

4. **Medium – Result payloads limited to strings** (`app/models.py:16-34`)
   - `Task.result`, `TaskResult.result`, and `TaskError.error_message` are typed as `str`, preventing structured or binary outputs even though task inputs accept arbitrary data. Relax these fields to `Any` (or a union) and let FastAPI serialize them.

5. **Medium – `make dev` target broken** (`Makefile:1-4`)
   - The dev target runs `uv run uvicorn main:app`, but the FastAPI application lives in `app/main.py`. Running `make dev` fails with `ModuleNotFoundError: No module named 'main'`. Point the command to `app.main:app` (and optionally `--reload-dir app`).

6. **Medium – Missing automated tests** (project root)
   - `pytest` exits with “no tests ran,” so regressions in queue semantics or cleanup behavior go undetected. Add unit tests for enqueue/get_task/cancel/result/error paths and for the cleanup coroutine.

## Tests

- `pytest` (fails: no tests collected)
