import os
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from pydantic import BaseModel

from messages import ESCALATION_MESSAGES, MAX_ESCALATION_LEVEL
from state import get_user_state, update_user_state

CALM_DOWN_TIME_MIN = int(os.environ.get("CALM_DOWN_TIME_MIN", "5"))
QUIET_HOUR_START = int(os.environ.get("QUIET_HOUR_START", "0"))
QUIET_HOUR_END = int(os.environ.get("QUIET_HOUR_END", "3"))
EXCLUDED_USER_IDS: set[str] = set(
    uid.strip()
    for uid in os.environ.get("EXCLUDED_USER_IDS", "").split(",")
    if uid.strip()
)

JST = timezone(timedelta(hours=9))

app = FastAPI()


class CheckMessageRequest(BaseModel):
    user_id: str
    channel_id: str
    message_id: str
    timestamp: str
    is_bot: bool


class CheckMessageResponse(BaseModel):
    noop: bool = False
    message: str | None = None


@app.post("/check-message", response_model=CheckMessageResponse)
def check_message(req: CheckMessageRequest) -> CheckMessageResponse:
    # 1. BOT ユーザーは無視
    if req.is_bot:
        return CheckMessageResponse(noop=True)

    # 2. 除外ユーザーは無視
    if req.user_id in EXCLUDED_USER_IDS:
        return CheckMessageResponse(noop=True)

    # 3. 対象時間帯の判定
    msg_dt = datetime.fromisoformat(req.timestamp)
    msg_jst = msg_dt.astimezone(JST)
    if not (QUIET_HOUR_START <= msg_jst.hour < QUIET_HOUR_END):
        return CheckMessageResponse(noop=True)

    # 4. Firestore からユーザー状態を取得
    user_state = get_user_state(req.user_id)

    # 5. 日付リセット（遅延評価）
    today_jst = msg_jst.strftime("%Y-%m-%d")
    escalation_level = user_state.escalation_level
    if user_state.last_reset_date != today_jst:
        escalation_level = 0

    # 6. クールダウン判定
    now_utc = msg_jst.astimezone(timezone.utc)
    if user_state.last_reply_at is not None:
        elapsed = now_utc - user_state.last_reply_at
        if elapsed < timedelta(minutes=CALM_DOWN_TIME_MIN):
            return CheckMessageResponse(noop=True)

    # 7. 返信メッセージの選択
    reply_message = ESCALATION_MESSAGES[escalation_level]

    # 8. 状態の更新
    new_level = min(escalation_level + 1, MAX_ESCALATION_LEVEL)
    update_user_state(
        user_id=req.user_id,
        escalation_level=new_level,
        last_reply_at=now_utc,
        last_reset_date=today_jst,
    )

    return CheckMessageResponse(message=reply_message)


@app.get("/health")
def health():
    return {"status": "ok"}
