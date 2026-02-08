from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from google.cloud import firestore

COLLECTION = "user_states"

_db: Optional[firestore.Client] = None


def get_db() -> firestore.Client:
    global _db
    if _db is None:
        _db = firestore.Client()
    return _db


@dataclass
class UserState:
    escalation_level: int
    last_reply_at: Optional[datetime]  # UTC
    last_reset_date: Optional[str]  # "YYYY-MM-DD" in JST


def get_user_state(user_id: str) -> UserState:
    doc = get_db().collection(COLLECTION).document(user_id).get()
    if doc.exists:
        data = doc.to_dict()
        return UserState(
            escalation_level=data.get("escalation_level", 0),
            last_reply_at=data.get("last_reply_at"),
            last_reset_date=data.get("last_reset_date"),
        )
    return UserState(escalation_level=0, last_reply_at=None, last_reset_date=None)


def update_user_state(
    user_id: str,
    escalation_level: int,
    last_reply_at: datetime,
    last_reset_date: str,
) -> None:
    get_db().collection(COLLECTION).document(user_id).set(
        {
            "escalation_level": escalation_level,
            "last_reply_at": last_reply_at,
            "last_reset_date": last_reset_date,
        },
        merge=True,
    )
