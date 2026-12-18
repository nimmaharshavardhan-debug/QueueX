import asyncio
import json

import api
import db


def _request_api(method: str, path: str, payload: dict | None = None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    messages = []
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {
                "type": "http.request",
                "body": body,
                "more_body": False,
            }
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "state": {},
    }

    asyncio.run(api.app(scope, receive, send))
    response_start = next(
        message for message in messages if message["type"] == "http.response.start"
    )
    response_body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    return response_start["status"], json.loads(response_body)


def _count_tokens() -> int:
    connection = db.get_connection()
    try:
        return connection.execute("SELECT COUNT(*) FROM tokens").fetchone()[0]
    finally:
        connection.close()


def test_post_token_returns_expected_status_and_response(isolated_database) -> None:
    status_code, response = _request_api(
        "POST",
        "/tokens",
        {"service_name": "Admissions", "demo_session_id": "demo-api-test"},
    )

    assert status_code == 201
    assert response == {
        "success": True,
        "token_code": "ADM-0001",
        "service": "Admissions",
        "status": "waiting",
        "queue_position": 1,
        "estimated_wait_minutes": 0,
    }


def test_post_token_rejects_unknown_service_without_inserting(
    isolated_database,
) -> None:
    status_code, response = _request_api(
        "POST",
        "/tokens",
        {"service_name": "Unknown Service"},
    )

    assert status_code == 400
    assert "Unknown service" in response["detail"]
    assert _count_tokens() == 0


def test_get_queue_returns_expected_response(isolated_database) -> None:
    status_code, response = _request_api("GET", "/queue/Admissions")

    assert status_code == 200
    assert response == {
        "service": "Admissions",
        "now_serving": None,
        "waiting_count": 0,
        "tokens_waiting": [],
    }


def test_get_queue_returns_404_for_unknown_service(isolated_database) -> None:
    status_code, response = _request_api("GET", "/queue/Unknown-Service")

    assert status_code == 404
    assert "Unknown service" in response["detail"]
