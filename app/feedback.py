"""Validated captain feedback and durable, retry-safe SQLite storage."""

from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, StringConstraints


FeedbackIdentifier = Annotated[str, StringConstraints(strict=True, pattern=r"\S")]


class FeedbackRequest(BaseModel):
    request_id: FeedbackIdentifier
    candidate_id: FeedbackIdentifier
    decision: Literal["approved", "rejected"]
    reason: Annotated[str, StringConstraints(strict=True)] | None = None


class FeedbackRecord(FeedbackRequest):
    feedback_id: str
    created_at: str


class FeedbackConflict(ValueError):
    """An existing candidate decision differs from the submitted feedback."""


def save_feedback(request: FeedbackRequest) -> tuple[FeedbackRecord, bool]:
    """Return the stored record and whether this request created it.

    A write transaction serializes the lookup and insert so concurrent retries
    cannot create duplicates or replace an earlier decision.
    """
    default_path = Path(__file__).resolve().parents[1] / "data" / "feedback.sqlite3"
    database_path = Path(os.environ.get("FORMATIONRESCUE_FEEDBACK_DB", default_path))
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(database_path, timeout=10)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS feedback (
                    feedback_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    candidate_id TEXT NOT NULL,
                    decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
                    reason TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE (request_id, candidate_id)
                )
            """)
            existing = connection.execute(
                "SELECT * FROM feedback WHERE request_id = ? AND candidate_id = ?",
                (request.request_id, request.candidate_id),
            ).fetchone()

            if existing is not None:
                record = FeedbackRecord(**dict(existing))
                if record.decision != request.decision or record.reason != request.reason:
                    raise FeedbackConflict(
                        "Feedback already exists for this request and candidate "
                        "with a different decision or reason."
                    )
                return record, False

            record = FeedbackRecord(
                **request.model_dump(),
                feedback_id=str(uuid4()),
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            connection.execute(
                """INSERT INTO feedback
                   (feedback_id, request_id, candidate_id, decision, reason, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    record.feedback_id,
                    record.request_id,
                    record.candidate_id,
                    record.decision,
                    record.reason,
                    record.created_at,
                ),
            )
        return record, True
