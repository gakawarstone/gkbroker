from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.broker import TaskBroker, broker
from app.main import app
from app.models import TaskPayload, TaskResult


pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


@pytest.fixture(autouse=True)
def clear_broker():
    broker.tasks.clear()
    broker.function_queues.clear()
    yield
    broker.tasks.clear()
    broker.function_queues.clear()


async def enqueue(client, function="parse", data=None):
    response = await client.post("/enqueue", json={"function": function, "data": data or []})
    assert response.status_code == 200
    return response.json()["task_id"]


async def claim(client, function="parse"):
    response = await client.post("/tasks/claim", params={"function": function})
    assert response.status_code == 200
    return response.json()


async def test_batch_enqueue_preserves_order_and_validates_whole_payload(client):
    response = await client.post(
        "/enqueue/batch",
        json={
            "tasks": [
                {"function": "parse", "data": [1]},
                {"function": "parse", "data": [2]},
                {"function": "index", "data": [3]},
            ]
        },
    )

    assert response.status_code == 200
    enqueued = response.json()["tasks"]
    assert [item["status"] for item in enqueued] == ["queued", "queued", "queued"]

    claimed = await client.post(
        "/tasks/claim/batch", params={"function": "parse", "limit": 10}
    )
    assert claimed.status_code == 200
    assert claimed.json() == {
        "tasks": [
            {"task_id": enqueued[0]["task_id"], "function": "parse", "data": [1]},
            {"task_id": enqueued[1]["task_id"], "function": "parse", "data": [2]},
        ]
    }

    invalid = await client.post(
        "/enqueue/batch",
        json={
            "tasks": [
                {"function": "parse", "data": [4]},
                {"function": "parse", "data": "not-a-list"},
            ]
        },
    )
    assert invalid.status_code == 422

    remaining = await client.post(
        "/tasks/claim/batch", params={"function": "parse", "limit": 10}
    )
    assert remaining.json() == {"tasks": []}


async def test_batch_claim_honours_limit_and_rejects_invalid_limits(client):
    response = await client.post(
        "/enqueue/batch",
        json={
            "tasks": [
                {"function": "work", "data": [1]},
                {"function": "work", "data": [2]},
                {"function": "work", "data": [3]},
            ]
        },
    )
    task_ids = [task["task_id"] for task in response.json()["tasks"]]

    first_claim = await client.post(
        "/tasks/claim/batch", params={"function": "work", "limit": 2}
    )
    second_claim = await client.post(
        "/tasks/claim/batch", params={"function": "work", "limit": 2}
    )

    assert [task["task_id"] for task in first_claim.json()["tasks"]] == task_ids[:2]
    assert [task["task_id"] for task in second_claim.json()["tasks"]] == task_ids[2:]
    assert (
        await client.post(
            "/tasks/claim/batch", params={"function": "work", "limit": 0}
        )
    ).status_code == 422
    assert (
        await client.post(
            "/tasks/claim/batch", params={"function": "work", "limit": 101}
        )
    ).status_code == 422


async def test_batch_result_submission_reports_each_outcome(client):
    running_id = await enqueue(client, function="result")
    queued_id = await enqueue(client, function="result")
    assert (await claim(client, "result"))["task_id"] == running_id

    response = await client.post(
        "/submit_results/batch",
        json={
            "results": [
                {"task_id": running_id, "result": {"ok": True}},
                {"task_id": "missing-id", "result": None},
                {"task_id": queued_id, "result": "too early"},
            ]
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "completed": [running_id],
        "missing": ["missing-id"],
        "rejected": [
            {
                "task_id": queued_id,
                "status": "queued",
                "reason": "Cannot complete task in pending state",
            }
        ],
    }
    assert (await client.get(f"/result/{running_id}")).json()["result"] == {"ok": True}


async def test_batch_error_submission_reports_each_outcome(client):
    running_id = await enqueue(client, function="error")
    completed_id = await enqueue(client, function="complete")
    assert (await claim(client, "error"))["task_id"] == running_id
    assert (await claim(client, "complete"))["task_id"] == completed_id
    assert (
        await client.post(
            "/submit_result", json={"task_id": completed_id, "result": "done"}
        )
    ).status_code == 200

    response = await client.post(
        "/submit_errors/batch",
        json={
            "errors": [
                {"task_id": running_id, "error_message": "boom"},
                {"task_id": "missing-id", "error_message": "gone"},
                {"task_id": completed_id, "error_message": "late"},
            ]
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "failed": [running_id],
        "missing": ["missing-id"],
        "rejected": [
            {
                "task_id": completed_id,
                "status": "completed",
                "reason": "Cannot fail task in completed state",
            }
        ],
    }
    assert (await client.get(f"/result/{running_id}")).json()["result"] == "boom"


@pytest.mark.parametrize(
    ("path", "field"),
    [
        ("/enqueue/batch", "tasks"),
        ("/submit_results/batch", "results"),
        ("/submit_errors/batch", "errors"),
    ],
)
async def test_mutating_batch_endpoints_reject_empty_lists(client, path, field):
    response = await client.post(path, json={field: []})
    assert response.status_code == 422


async def test_batch_results_returns_completed_result_by_task_id(client):
    task_id = await enqueue(client, data=[{"document": "example"}])
    result = {"pages": 3, "text": "parsed"}
    assert (await claim(client))["task_id"] == task_id

    response = await client.post("/submit_result", json={"task_id": task_id, "result": result})
    assert response.status_code == 200

    response = await client.post("/results/batch", json={"task_ids": [task_id]})

    assert response.status_code == 200
    assert response.json() == {"tasks": {task_id: {"status": "completed", "result": result}}}


async def test_batch_results_handles_mixed_statuses_and_missing_ids(client):
    running_id = await enqueue(client)
    queued_id = await enqueue(client)
    failed_id = await enqueue(client, function="fail")
    cancelled_id = await enqueue(client)

    assert (await claim(client))["task_id"] == running_id
    assert (await claim(client, "fail"))["task_id"] == failed_id

    response = await client.post(
        "/submit_error", json={"task_id": failed_id, "error_message": "boom"}
    )
    assert response.status_code == 200

    response = await client.request(
        "DELETE", "/cancel/batch", json={"task_ids": [cancelled_id]}
    )
    assert response.status_code == 200

    response = await client.post(
        "/results/batch",
        json={"task_ids": [queued_id, failed_id, running_id, cancelled_id, "missing-id"]},
    )

    assert response.status_code == 200
    assert response.json() == {
        "tasks": {
            queued_id: {"status": "queued"},
            failed_id: {"status": "failed", "error_message": "boom"},
            running_id: {"status": "running"},
            cancelled_id: {"status": "cancelled"},
            "missing-id": {"status": "missing"},
        }
    }


async def test_batch_results_rejects_invalid_payloads(client):
    missing_field = await client.post("/results/batch", json={})
    empty_ids = await client.post("/results/batch", json={"task_ids": []})
    wrong_type = await client.post("/results/batch", json={"task_ids": "task-1"})

    assert missing_field.status_code == 422
    assert empty_ids.status_code == 422
    assert wrong_type.status_code == 422


async def test_batch_cancel_cancels_pending_and_running_tasks(client):
    running_id = await enqueue(client)
    pending_id = await enqueue(client)
    completed_id = await enqueue(client, function="complete")
    failed_id = await enqueue(client, function="fail")

    assert (await claim(client))["task_id"] == running_id
    assert (await claim(client, "complete"))["task_id"] == completed_id
    assert (await claim(client, "fail"))["task_id"] == failed_id

    response = await client.post(
        "/submit_result", json={"task_id": completed_id, "result": {"ok": True}}
    )
    assert response.status_code == 200
    response = await client.post(
        "/submit_error", json={"task_id": failed_id, "error_message": "bad"}
    )
    assert response.status_code == 200

    response = await client.request(
        "DELETE",
        "/cancel/batch",
        json={"task_ids": [pending_id, running_id, completed_id, failed_id, "missing-id"]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["cancelled"] == [pending_id, running_id]
    assert body["missing"] == ["missing-id"]
    assert body["not_cancelled"] == [
        {"task_id": completed_id, "status": "completed", "reason": "task is already finished"},
        {"task_id": failed_id, "status": "failed", "reason": "task is already finished"},
    ]

    response = await client.post(
        "/results/batch", json={"task_ids": [pending_id, running_id]}
    )
    assert response.status_code == 200
    assert response.json() == {
        "tasks": {
            pending_id: {"status": "cancelled"},
            running_id: {"status": "cancelled"},
        }
    }

    response = await client.request(
        "DELETE", "/cancel/batch", json={"task_ids": [pending_id, running_id]}
    )
    assert response.status_code == 200
    assert response.json() == {
        "cancelled": [pending_id, running_id],
        "missing": [],
        "not_cancelled": [],
    }


async def test_existing_single_task_apis_still_work(client):
    task_id = await enqueue(client)

    response = await client.get("/result/{task_id}".format(task_id=task_id))
    assert response.status_code == 200
    assert response.json() == {"task_id": task_id, "status": "queued", "result": None}

    response = await client.request("DELETE", "/cancel/{task_id}".format(task_id=task_id))
    assert response.status_code == 200
    assert response.json() == {"task_id": task_id, "status": "cancelled"}


async def test_results_require_processing_task_and_cannot_overwrite_terminal_state(client):
    task_id = await enqueue(client)

    pending_result = await client.post(
        "/submit_result", json={"task_id": task_id, "result": "early"}
    )
    assert pending_result.status_code == 409
    assert pending_result.json()["detail"]["status"] == "queued"

    assert (await claim(client))["task_id"] == task_id
    completed = await client.post(
        "/submit_result", json={"task_id": task_id, "result": "done"}
    )
    assert completed.status_code == 200

    late_error = await client.post(
        "/submit_error", json={"task_id": task_id, "error_message": "late"}
    )
    assert late_error.status_code == 409
    result_response = await client.get(f"/result/{task_id}")
    assert result_response.json() == {
        "task_id": task_id,
        "status": "completed",
        "result": "done",
    }


async def test_result_submission_distinguishes_missing_task(client):
    response = await client.post(
        "/submit_result", json={"task_id": "missing", "result": None}
    )
    assert response.status_code == 404


async def test_empty_function_queues_are_pruned():
    local_broker = TaskBroker()
    first = local_broker.enqueue(TaskPayload(function="claim", data=[]))
    second = local_broker.enqueue(TaskPayload(function="cancel", data=[]))

    assert local_broker.get_task("claim") == first
    assert "claim" not in local_broker.function_queues
    assert local_broker.cancel(second.id) == second
    assert "cancel" not in local_broker.function_queues


async def test_cleanup_uses_terminal_timestamp_not_creation_timestamp():
    local_broker = TaskBroker()
    old_task = local_broker.enqueue(TaskPayload(function="work", data=[]))
    old_task.created_at = datetime.now(timezone.utc) - timedelta(days=10)
    local_broker.get_task("work")
    local_broker.submit_result(TaskResult(task_id=old_task.id, result="done"))

    cutoff = datetime.now(timezone.utc) - timedelta(days=1)
    assert local_broker.remove_finished_before(cutoff) == 0

    old_task.finished_at = datetime.now(timezone.utc) - timedelta(days=2)
    assert local_broker.remove_finished_before(cutoff) == 1
    assert local_broker.get_status(old_task.id) is None
