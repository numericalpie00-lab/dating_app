from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import db
from ..auth import current_user_id
from ..ws import hub

router = APIRouter(prefix="/api", tags=["matches"])


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@router.get("/matches")
async def list_matches(user_id: int = Depends(current_user_id)):
    rows = await db.pool.fetch(
        """
        SELECT m.id, m.created_at,
               u.id AS other_id, u.name, u.photo_url, u.bio,
               lm.body AS last_message, lm.sender_id AS last_sender_id,
               lm.created_at AS last_message_at
        FROM matches m
        JOIN users u
          ON u.id = CASE WHEN m.user_a = $1 THEN m.user_b ELSE m.user_a END
        LEFT JOIN LATERAL (
            SELECT body, sender_id, created_at
            FROM messages WHERE match_id = m.id
            ORDER BY id DESC LIMIT 1
        ) lm ON TRUE
        WHERE m.user_a = $1 OR m.user_b = $1
        ORDER BY COALESCE(lm.created_at, m.created_at) DESC
        """,
        user_id,
    )
    return {
        "matches": [
            {
                "id": r["id"],
                "created_at": r["created_at"].isoformat(),
                "other": {
                    "id": r["other_id"],
                    "name": r["name"],
                    "photo_url": r["photo_url"],
                    "bio": r["bio"],
                },
                "last_message": r["last_message"],
                "last_sender_id": r["last_sender_id"],
            }
            for r in rows
        ]
    }


async def _match_or_403(match_id: int, user_id: int):
    row = await db.pool.fetchrow("SELECT * FROM matches WHERE id=$1", match_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Match not found")
    if user_id not in (row["user_a"], row["user_b"]):
        raise HTTPException(status_code=403, detail="Not your match")
    return row


@router.get("/matches/{match_id}/messages")
async def list_messages(
    match_id: int,
    user_id: int = Depends(current_user_id),
    before_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    await _match_or_403(match_id, user_id)
    if before_id is None:
        rows = await db.pool.fetch(
            "SELECT id, sender_id, body, created_at FROM messages "
            "WHERE match_id=$1 ORDER BY id DESC LIMIT $2",
            match_id,
            limit,
        )
    else:
        rows = await db.pool.fetch(
            "SELECT id, sender_id, body, created_at FROM messages "
            "WHERE match_id=$1 AND id < $2 ORDER BY id DESC LIMIT $3",
            match_id,
            before_id,
            limit,
        )
    return {
        "messages": [
            {
                "id": r["id"],
                "sender_id": r["sender_id"],
                "body": r["body"],
                "created_at": r["created_at"].isoformat(),
            }
            for r in reversed(rows)
        ]
    }


@router.post("/matches/{match_id}/messages", status_code=201)
async def send_message(
    match_id: int,
    body: MessageIn,
    user_id: int = Depends(current_user_id),
):
    match = await _match_or_403(match_id, user_id)
    row = await db.pool.fetchrow(
        "INSERT INTO messages (match_id, sender_id, body) VALUES ($1,$2,$3) "
        "RETURNING id, created_at",
        match_id,
        user_id,
        body.body,
    )
    message = {
        "id": row["id"],
        "match_id": match_id,
        "sender_id": user_id,
        "body": body.body,
        "created_at": row["created_at"].isoformat(),
    }
    other = match["user_b"] if match["user_a"] == user_id else match["user_a"]
    await hub.publish([other], {"type": "message", "message": message})
    return message
