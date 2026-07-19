from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional

from .models import Task, TaskError, TaskPayload, TaskResult, TaskStatus


class TaskNotFoundError(KeyError):
    """Raised when a task ID is unknown to the broker."""


class InvalidTaskStateError(ValueError):
    """Raised when an operation is invalid for the task's current state."""

    def __init__(self, task: Task, operation: str):
        self.task = task
        self.operation = operation
        super().__init__(f"Cannot {operation} task in {task.status.value} state")


class TaskBroker:
    def __init__(self):
        self.tasks: Dict[str, Task] = {}
        self.function_queues: Dict[str, deque[str]] = {}

    def enqueue(self, payload: TaskPayload) -> Task:
        task = Task(function=payload.function, data=payload.data)
        self.tasks[task.id] = task

        self.function_queues.setdefault(task.function, deque()).append(task.id)
        return task

    def enqueue_many(self, payloads: List[TaskPayload]) -> List[Task]:
        return [self.enqueue(payload) for payload in payloads]

    def _task(self, task_id: str) -> Task:
        try:
            return self.tasks[task_id]
        except KeyError:
            raise TaskNotFoundError(task_id) from None

    @staticmethod
    def _finish(task: Task, status: TaskStatus) -> None:
        task.status = status
        task.finished_at = datetime.now(timezone.utc)

    def _remove_from_queue(self, task: Task) -> None:
        queue = self.function_queues.get(task.function)
        if queue is None:
            return
        try:
            queue.remove(task.id)
        except ValueError:
            pass
        if not queue:
            self.function_queues.pop(task.function, None)

    def cancel(self, task_id: str) -> Optional[Task]:
        task = self.tasks.get(task_id)
        if task is None:
            return None

        if task.status in (TaskStatus.PENDING, TaskStatus.PROCESSING):
            self._remove_from_queue(task)
            self._finish(task, TaskStatus.CANCELLED)
            return task
        return None

    def get_task(self, function_name: str) -> Optional[Task]:
        queue = self.function_queues.get(function_name)
        if not queue:
            self.function_queues.pop(function_name, None)
            return None

        while queue:
            task_id = queue.popleft()
            task = self.tasks.get(task_id)
            if task and task.status == TaskStatus.PENDING:
                task.status = TaskStatus.PROCESSING
                if not queue:
                    self.function_queues.pop(function_name, None)
                return task

        self.function_queues.pop(function_name, None)
        return None

    def get_tasks(self, function_name: str, limit: int) -> List[Task]:
        tasks = []
        for _ in range(limit):
            task = self.get_task(function_name)
            if task is None:
                break
            tasks.append(task)
        return tasks

    def submit_result(self, result: TaskResult) -> None:
        task = self._task(result.task_id)
        if task.status != TaskStatus.PROCESSING:
            raise InvalidTaskStateError(task, "complete")
        task.result = result.result
        self._finish(task, TaskStatus.COMPLETED)

    def submit_error(self, error: TaskError) -> None:
        task = self._task(error.task_id)
        if task.status != TaskStatus.PROCESSING:
            raise InvalidTaskStateError(task, "fail")
        task.result = error.error_message
        self._finish(task, TaskStatus.FAILED)

    def get_status(self, task_id: str) -> Optional[Task]:
        return self.tasks.get(task_id)

    def remove_finished_before(self, cutoff: datetime) -> int:
        expired_ids = [
            task_id
            for task_id, task in self.tasks.items()
            if task.finished_at is not None and task.finished_at < cutoff
        ]
        for task_id in expired_ids:
            del self.tasks[task_id]
        return len(expired_ids)


broker = TaskBroker()
