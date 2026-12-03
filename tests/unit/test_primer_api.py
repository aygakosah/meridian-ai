from fastapi.testclient import TestClient

from primer.api import app

client = TestClient(app)  # calls the app in-process: no server, no network


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_late_shipments_endpoint() -> None:
    response = client.get("/shipments/late", params={"today": "2026-12-20"})
    assert response.status_code == 200
    assert response.json() == [
        {"order_id": "ORD-2", "days_late": 10},
        {"order_id": "ORD-1", "days_late": 5},
        {"order_id": "ORD-4", "days_late": 2},
    ]


def test_bad_date_is_rejected_with_422() -> None:
    response = client.get("/shipments/late", params={"today": "not-a-date"})
    assert response.status_code == 422  # FastAPI validated the input for us


def test_status_lookups_run_concurrently() -> None:
    body = client.get("/shipments/status").json()
    assert len(body["statuses"]) == 4
    assert body["seconds"] < 2  # sequential would be ~4 seconds
