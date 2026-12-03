"""HTTP API. Blocking SQLite work runs in FastAPI's worker threads."""
import logging
import sqlite3
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Header, Path
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from seatclaim import db

logger = logging.getLogger(__name__)
Code = Annotated[str, StringConstraints(strict=True, pattern=db.CODE_PATTERN)]


class ReservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attendee_ref: Code


def create_app(database_path=None):
    path = database_path if database_path is not None else db.db_path()

    @asynccontextmanager
    async def lifespan(app):
        db.initialize(path)
        yield

    app = FastAPI(title="Seatclaim API", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(sqlite3.Error)
    async def database_error(request, exc):
        # Extended result codes retain the primary code in their low byte.
        code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return Response(db.error("BUSY"), status_code=503, media_type="application/json", headers={"Retry-After": "1"})
        logger.error("Database operation failed", exc_info=(type(exc), exc, exc.__traceback__))
        return Response(db.error("INTERNAL_ERROR"), status_code=500, media_type="application/json")

    @app.get("/v1/workshops/{workshop_id}")
    def get_workshop(workshop_id: Annotated[str, Path(pattern=db.CODE_PATTERN)]):
        result = db.workshop(path, workshop_id)
        if result is None:
            return Response(db.error("WORKSHOP_NOT_FOUND"), status_code=404, media_type="application/json")
        return result

    @app.post("/v1/workshops/{workshop_id}/reservations", status_code=201)
    def post_reservation(
        workshop_id: Annotated[str, Path(pattern=db.CODE_PATTERN)],
        payload: ReservationInput,
        idempotency_key: Annotated[str, Header(pattern=db.KEY_PATTERN)],
    ):
        status, body = db.reserve(path, idempotency_key, workshop_id, payload.attendee_ref)
        return Response(body, status_code=status, media_type="application/json")

    return app


app = create_app()
