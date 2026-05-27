import asyncio
from datetime import datetime, timedelta, timezone
from .broker import broker
from .models import TaskStatus

async def cleanup_tasks_job(interval_seconds: int = 3600, expiration_days: int = 1):
    """Background task to remove old completed/failed tasks."""
    while True:
        try:
            now = datetime.now(timezone.utc)
            expiration_cutoff = now - timedelta(days=expiration_days)
            
            # Identify tasks to delete
            to_delete = [
                task_id
                for task_id, task in broker.tasks.items()
                if task.status in [TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED]
                and task.created_at < expiration_cutoff
            ]
            
            # Perform deletion
            for task_id in to_delete:
                if task_id in broker.tasks:
                    del broker.tasks[task_id]
            
            await asyncio.sleep(interval_seconds)
        except Exception:
            # Prevent background task from dying on unexpected errors
            await asyncio.sleep(60)
