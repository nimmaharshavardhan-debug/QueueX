import re
import sqlite3

import db


SERVICE_PREFIXES = {
    "Admissions": "ADM",
    "Fee Payment": "FEE",
    "Certificate Request": "CER",
    "General Enquiry": "GEN",
}


def list_services() -> list[str]:
    return db.get_active_services()


def _validate_service(service_name: str) -> str:
    if not isinstance(service_name, str):
        raise ValueError("Choose one of the available services.")

    normalized_name = service_name.strip()
    if normalized_name not in list_services():
        raise ValueError("Unknown service. Choose one of the available services.")

    return normalized_name


def _find_token(token_code: str) -> db.TokenRecord:
    token = db.get_token_record(token_code)
    if token is None:
        raise ValueError("Token not found.")

    return token


def create_token(
    service_name: str,
    demo_session_id: str | None = None,
) -> dict[str, str | int | None | bool]:
    normalized_name = _validate_service(service_name)
    if demo_session_id is not None and not re.fullmatch(
        r"demo-[A-Za-z0-9_-]{1,60}",
        demo_session_id.strip(),
    ):
        raise ValueError(
            "demo_session_id must be a synthetic ID beginning with 'demo-'."
        )

    token_code = db.create_waiting_token(
        normalized_name,
        SERVICE_PREFIXES[normalized_name],
        demo_session_id.strip() if demo_session_id is not None else None,
    )
    return {"success": True, **get_token_status(token_code)}


def generate_token(service_name: str) -> dict[str, str | bool]:
    try:
        token = create_token(service_name)
    except ValueError as error:
        return {"success": False, "error": str(error)}
    except sqlite3.Error:
        return {
            "success": False,
            "error": db.DATABASE_ERROR_MESSAGE,
        }

    token_id = token["token_code"]
    service = token["service"]
    status = token["status"]
    if (
        not isinstance(token_id, str)
        or not isinstance(service, str)
        or not isinstance(status, str)
    ):
        raise RuntimeError("Backend returned incomplete token details.")

    return {
        "success": True,
        "token_id": token_id,
        "service": service,
        "status": status,
        "message": "Token created.",
    }


def calculate_queue_position(token_code: str) -> int | None:
    token = _find_token(token_code)
    if token["status"] != "waiting":
        return None

    waiting_ahead = db.count_waiting_ahead(
        token["service_id"],
        token["token_id"],
    )
    return waiting_ahead + 1


def calculate_estimated_wait(token_code: str) -> int:
    token = _find_token(token_code)
    if token["status"] != "waiting":
        return 0

    waiting_ahead = db.count_waiting_ahead(
        token["service_id"],
        token["token_id"],
    )
    serving_token = db.get_serving_token(token["service_id"])
    people_ahead = waiting_ahead + (1 if serving_token else 0)
    return people_ahead * token["avg_service_minutes"]


def get_token_status(token_code: str) -> dict[str, str | int | None]:
    token = _find_token(token_code)
    position = calculate_queue_position(token_code)
    estimated_wait = calculate_estimated_wait(token_code)
    serving_token = db.get_serving_token(token["service_id"])

    return {
        "token_code": token["token_code"],
        "service": token["service_name"],
        "status": token["status"],
        "queue_position": position,
        "people_ahead": position - 1 if position is not None else 0,
        "now_serving": serving_token,
        "estimated_wait_minutes": estimated_wait,
        "eta_label": (
            f"Approximate wait: {estimated_wait} minutes"
            if token["status"] in ("waiting", "serving")
            else None
        ),
    }


def get_queue_status(
    service_name: str,
) -> dict[str, str | int | list[str] | None]:
    normalized_name = _validate_service(service_name)
    queue_snapshot = db.get_queue_snapshot(normalized_name)
    if queue_snapshot is None:
        raise ValueError("Unknown service. Choose one of the available services.")

    tokens_waiting = queue_snapshot["tokens_waiting"]

    return {
        "service": queue_snapshot["service"],
        "now_serving": queue_snapshot["now_serving"],
        "waiting_count": len(tokens_waiting),
        "tokens_waiting": tokens_waiting,
    }


def call_next(service_name: str) -> dict[str, str | int | None | bool]:
    normalized_name = _validate_service(service_name)
    result = db.call_next_token(normalized_name)
    if not result["success"]:
        return result

    token_code = result.get("token_code")
    if not isinstance(token_code, str):
        raise RuntimeError("Database did not return the called token code.")

    return {"success": True, **get_token_status(token_code)}


def complete_current(service_name: str) -> dict[str, str | int | None | bool]:
    normalized_name = _validate_service(service_name)
    token_code = db.complete_current_token(normalized_name)
    if token_code is None:
        return {
            "success": False,
            "error": "There is no serving token for this service.",
        }

    return {"success": True, **get_token_status(token_code)}
