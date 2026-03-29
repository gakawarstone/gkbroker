import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from .api import router
from .tasks import cleanup_tasks_job

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start cleanup task
    cleanup_job = asyncio.create_task(cleanup_tasks_job())
    yield
    # Cancel cleanup task on shutdown
    cleanup_job.cancel()
    try:
        await cleanup_job
    except asyncio.CancelledError:
        pass

app = FastAPI(title="gkbroker", lifespan=lifespan)
app.include_router(router)
