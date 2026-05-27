import pytest
from fastapi.testclient import TestClient

from app.broker import broker
from app.main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_broker():
    broker.tasks.clear()
    broker.function_queues.clear()
    yield
    broker.tasks.clear()
    broker.function_queues.clear()


def enqueue(function="parse", data=None):
    response = client.post("/enqueue", json={"function": function, "data": data or []})
    assert response.status_code == 200
    return response.json()["task_id"]


def test_batch_results_returns_completed_result_by_task_id():
    task_id = enqueue(data=[{"document": "example"}])
    result = {"pages": 3, "text": "parsed"}

    response = client.post("/submit_result", json={"task_id": task_id, "result": result})
    assert response.status_code == 200

    response = client.post("/results/batch", json={"task_ids": [task_id]})

    assert response.status_code == 200
    assert response.json() == {"tasks": {task_id: {"status": "completed", "result": result}}}


def test_batch_results_handles_mixed_statuses_and_missing_ids():
    running_id = enqueue()
    queued_id = enqueue()
    failed_id = enqueue()
    cancelled_id = enqueue()

    response = client.get("/get_task", params={"function": "parse"})
    assert response.status_code == 200
    assert response.json()["task_id"] == running_id

    response = client.post("/submit_error", json={"task_id": failed_id, "error_message": "boom"})
    assert response.status_code == 200

    response = client.request("DELETE", "/cancel/batch", json={"task_ids": [cancelled_id]})
    assert response.status_code == 200

    response = client.post(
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


def test_batch_results_rejects_invalid_payloads():
    missing_field = client.post("/results/batch", json={})
    empty_ids = client.post("/results/batch", json={"task_ids": []})
    wrong_type = client.post("/results/batch", json={"task_ids": "task-1"})

    assert missing_field.status_code == 422
    assert empty_ids.status_code == 422
    assert wrong_type.status_code == 422


def test_batch_cancel_cancels_pending_and_running_tasks():
    running_id = enqueue()
    pending_id = enqueue()
    completed_id = enqueue()
    failed_id = enqueue()

    response = client.get("/get_task", params={"function": "parse"})
    assert response.status_code == 200
    assert response.json()["task_id"] == running_id

    response = client.post("/submit_result", json={"task_id": completed_id, "result": {"ok": True}})
    assert response.status_code == 200
    response = client.post("/submit_error", json={"task_id": failed_id, "error_message": "bad"})
    assert response.status_code == 200

    response = client.request(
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

    response = client.post("/results/batch", json={"task_ids": [pending_id, running_id]})
    assert response.status_code == 200
    assert response.json() == {
        "tasks": {
            pending_id: {"status": "cancelled"},
            running_id: {"status": "cancelled"},
        }
    }

    response = client.request("DELETE", "/cancel/batch", json={"task_ids": [pending_id, running_id]})
    assert response.status_code == 200
    assert response.json() == {"cancelled": [pending_id, running_id], "missing": [], "not_cancelled": []}


def test_existing_single_task_apis_still_work():
    task_id = enqueue()

    response = client.get("/result/{task_id}".format(task_id=task_id))
    assert response.status_code == 200
    assert response.json() == {"task_id": task_id, "status": "pending", "result": None}

    response = client.request("DELETE", "/cancel/{task_id}".format(task_id=task_id))
    assert response.status_code == 200
    assert response.json() == {"task_id": task_id, "status": "cancelled"}
