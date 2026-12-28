import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-api-key")
    monkeypatch.setenv("QA_ANALYTICS_DB", str(tmp_path / "usage.db"))

    from app import main

    def fake_ask(question, images, history=None):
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

    def failing_ask(question, images, history=None):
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


def test_ask_passes_history_to_qa(client, monkeypatch):
    from app import main

    received_history = []

    def fake_ask(question, images, history=None):
        received_history.extend(history or [])
        return {
            "question": question,
            "answer": "测试回答",
            "images": [],
            "usage": {},
        }

    monkeypatch.setattr(main, "ask_question", fake_ask)

    response = client.post(
        "/ask",
        json={
            "question": "那怎么配置？",
            "history": [
                {"role": "user", "content": "我是 Windows 环境"},
                {"role": "assistant", "content": "好的，后续按 Windows 处理。"},
            ],
        },
    )

    assert response.status_code == 200
    assert received_history == [
        {"role": "user", "content": "我是 Windows 环境"},
        {"role": "assistant", "content": "好的，后续按 Windows 处理。"},
    ]


def test_ask_rejects_invalid_history_role(client):
    response = client.post(
        "/ask",
        json={
            "question": "当前问题",
            "history": [
                {"role": "system", "content": "非法角色"},
            ],
        },
    )

    assert response.status_code == 422


def test_history_is_limited_to_recent_200_messages(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-api-key")

    from app import knowledge_qa

    history = [
        {"role": "user", "content": f"消息 {index}"}
        for index in range(201)
    ]

    normalized = knowledge_qa.normalize_history(history)

    assert len(normalized) == 200
    assert normalized[0]["content"] == "消息 1"
    assert normalized[-1]["content"] == "消息 200"


def test_history_is_limited_by_total_length(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-api-key")

    from app import knowledge_qa

    history = [
        {"role": "user", "content": "x" * 8000}
        for _ in range(16)
    ]

    normalized = knowledge_qa.normalize_history(history)

    assert len(normalized) == 15
    assert sum(len(item["content"]) for item in normalized) == 120000


def test_history_is_included_in_model_messages(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-api-key")

    from app import knowledge_qa

    monkeypatch.setattr(knowledge_qa, "load_manual", lambda: "手册内容")
    monkeypatch.setattr(
        knowledge_qa,
        "retrieve_images",
        lambda question: [],
    )
    monkeypatch.setattr(
        knowledge_qa,
        "filter_images_by_system",
        lambda images, question: images,
    )

    captured_payload = {}

    def fake_create(**payload):
        captured_payload.update(payload)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="模型回答",
                        reasoning_content=None,
                    )
                )
            ],
            model="test-model",
            usage=None,
        )

    monkeypatch.setattr(
        knowledge_qa.client.chat.completions,
        "create",
        fake_create,
    )

    result = knowledge_qa.ask_question(
        "那怎么配置？",
        [],
        [{"role": "user", "content": "我是 Windows 环境"}],
    )

    messages = captured_payload["messages"]

    assert result["answer"] == "模型回答"
    assert messages[0]["role"] == "system"
    assert messages[1] == {
        "role": "user",
        "content": "我是 Windows 环境",
    }
    assert messages[2]["role"] == "user"
    assert "那怎么配置？" in messages[2]["content"][0]["text"]


def test_ask_accepts_more_than_three_images(client, monkeypatch):
    from app import main

    received_images = []

    def fake_ask(question, images, history=None):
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
