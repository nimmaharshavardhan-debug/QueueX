import logging
import sqlite3
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

import backend
import db


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    db.initialize_database()
    yield


app = FastAPI(title="QueueX API", lifespan=lifespan)


class CreateTokenRequest(BaseModel):
    service_name: str = Field(min_length=1)
    demo_session_id: str | None = None


@app.post("/tokens", status_code=status.HTTP_201_CREATED)
def create_token(request: CreateTokenRequest) -> dict[str, str | int | bool]:
    try:
        token = backend.create_token(
            request.service_name,
            request.demo_session_id,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except sqlite3.Error as error:
        logger.exception("Database error while creating QueueX token.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Token could not be created due to a database error.",
        ) from error

    return {
        "success": True,
        "token_code": token["token_code"],
        "service": token["service"],
        "status": token["status"],
        "queue_position": token["queue_position"],
        "estimated_wait_minutes": token["estimated_wait_minutes"],
    }


@app.get("/queue/{service_name}")
def get_queue(service_name: str) -> dict[str, str | int | list[str] | None]:
    try:
        return backend.get_queue_status(service_name)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except sqlite3.Error as error:
        logger.exception("Database error while reading QueueX queue.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Queue status could not be read due to a database error.",
        ) from error