import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-api-key")
    monkeypatch.setenv("QA_ANALYTICS_DB", str(tmp_path / "usage.db"))

    from app import main

    def fake_ask(question, images):
        return {
            "question": question,
            "answer": "测试回答",
            "images": [],
            "usage": {
                "model": "test-model",
                "prompt_tokens": 10,
                "completion_tokens": 5,
            },
        }

    monkeypatch.setattr(main, "ask_question", fake_ask)

    return TestClient(main.app)


def test_ask_success_is_recorded(client):
    response = client.post(
        "/ask",
        json={"question": "如何配置 Pi Agent？"},
        headers={"X-Session-ID": "session-1"},
    )

    assert response.status_code == 200
    assert response.json()["success"] is True

    events = client.get("/admin/events")

    assert events.status_code == 200
    items = events.json()["items"]
    assert len(items) == 1
    assert items[0]["session_id"] == "session-1"
    assert items[0]["question"] == "如何配置 Pi Agent？"
    assert items[0]["status"] == "success"
    assert items[0]["answer_length"] == len("测试回答")
    assert items[0]["model"] == "test-model"
    assert items[0]["prompt_tokens"] == 10
    assert items[0]["completion_tokens"] == 5


def test_ask_failure_is_recorded(client, monkeypatch):
    from app import main

    def failing_ask(question, images):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(main, "ask_question", failing_ask)

    response = client.post(
        "/ask",
        json={"question": "触发失败"},
        headers={"X-Session-ID": "session-2"},
    )

    assert response.status_code == 500

    stats = client.get("/admin/stats?days=7")

    assert stats.status_code == 200
    body = stats.json()
    assert body["total_count"] == 1
    assert body["success_count"] == 0
    assert body["error_count"] == 1
    assert body["recent_errors"][0]["error"] == "model unavailable"


def test_ask_works_without_session_header(client):
    response = client.post("/ask", json={"question": "匿名问题"})

    assert response.status_code == 200
    assert response.json()["success"] is True

    events = client.get("/admin/events")

    assert events.json()["items"][0]["session_id"] is None


def test_ask_accepts_more_than_three_images(client, monkeypatch):
    from app import main

    received_images = []

    def fake_ask(question, images):
        received_images.extend(images)
        return {
            "question": question,
            "answer": "测试回答",
            "images": [],
            "usage": {},
        }

    monkeypatch.setattr(main, "ask_question", fake_ask)

    images = [
        "data:image/png;base64,AAAA"
        for _ in range(5)
    ]
    response = client.post(
        "/ask",
        json={"question": "分析这些日志截图", "images": images},
    )

    assert response.status_code == 200
    assert len(received_images) == 5


def test_admin_is_public(client):
    response = client.get("/admin/stats")

    assert response.status_code == 200
    assert response.json()["days"] == 7


def test_admin_page_is_served(client):
    response = client.get("/admin")

    assert response.status_code == 200
    assert "使用监控后台" in response.text


def test_event_pagination(client, monkeypatch):
    from app import analytics

    for index in range(3):
        assert analytics.record_usage(
            session_id=f"session-{index}",
            question=f"问题 {index}",
            status="success",
            duration_ms=10,
        )

    response = client.get("/admin/events?limit=2&offset=0")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["limit"] == 2
    assert body["offset"] == 0
    assert len(body["items"]) == 2
    assert body["items"][0]["question"] == "问题 2"


def test_retention_cleanup(tmp_path, monkeypatch):
    from app import analytics

    database_path = tmp_path / "retention.db"
    monkeypatch.setenv("QA_ANALYTICS_DB", str(database_path))
    monkeypatch.setenv("QA_ANALYTICS_RETENTION_DAYS", "7")

    assert analytics.record_usage(
        session_id="session-current",
        question="当前问题",
        status="success",
        duration_ms=10,
    )

    old_time = (
        datetime.now(timezone.utc) - timedelta(days=8)
    ).isoformat(timespec="milliseconds")

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO usage_events (
                created_at, session_id, question, status, duration_ms
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (old_time, "session-old", "旧问题", "success", 10),
        )

    assert analytics.record_usage(
        session_id="session-new",
        question="新问题",
        status="success",
        duration_ms=10,
    )

    with sqlite3.connect(database_path) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM usage_events"
        ).fetchone()[0]

    assert count == 2
