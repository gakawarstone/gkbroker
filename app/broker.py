from typing import Dict, Optional, List, Any
from collections import deque
from .models import Task, TaskStatus, TaskPayload, TaskResult, TaskError

class TaskBroker:
    def __init__(self):
        # Consolidated storage
        self.tasks: Dict[str, Task] = {}
        # Function-specific queues
        self.function_queues: Dict[str, deque] = {}

    def enqueue(self, payload: TaskPayload) -> Task:
        task = Task(function=payload.function, data=payload.data)
        self.tasks[task.id] = task

        if task.function not in self.function_queues:
            self.function_queues[task.function] = deque()
        self.function_queues[task.function].append(task.id)
        
        return task

    def cancel(self, task_id: str) -> Optional[Task]:
        if task_id not in self.tasks:
            return None

        task = self.tasks[task_id]
        if task.status in (TaskStatus.PENDING, TaskStatus.PROCESSING):
            if task.function in self.function_queues and task_id in self.function_queues[task.function]:
                self.function_queues[task.function].remove(task_id)
            task.status = TaskStatus.CANCELLED
            return task
        return None

    def get_task(self, function_name: str) -> Optional[Task]:
        if function_name not in self.function_queues or not self.function_queues[function_name]:
            return None

        while self.function_queues[function_name]:
            task_id = self.function_queues[function_name].popleft()
            task = self.tasks.get(task_id)
            if task and task.status == TaskStatus.PENDING:
                task.status = TaskStatus.PROCESSING
                return task

        return None

    def submit_result(self, result: TaskResult) -> bool:
        if result.task_id not in self.tasks:
            return False
        
        task = self.tasks[result.task_id]
        if task.status == TaskStatus.CANCELLED:
            return False
        task.result = result.result
        task.status = TaskStatus.COMPLETED
        return True

    def submit_error(self, error: TaskError) -> bool:
        if error.task_id not in self.tasks:
            return False
        
        task = self.tasks[error.task_id]
        if task.status == TaskStatus.CANCELLED:
            return False
        task.result = error.error_message
        task.status = TaskStatus.FAILED
        return True

    def get_status(self, task_id: str) -> Optional[Task]:
        return self.tasks.get(task_id)

# Singleton instance
broker = TaskBroker()
