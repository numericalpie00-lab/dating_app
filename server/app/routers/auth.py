from datetime import date

import asyncpg
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field, field_validator

from .. import cache, db
from ..auth import create_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

GENDERS = {"woman", "man", "nonbinary"}
PREFS = GENDERS | {"everyone"}


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=80)
    birthdate: date
    gender: str
    pref_gender: str = "everyone"
    bio: str = Field(default="", max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("gender")
    @classmethod
    def _gender(cls, v: str) -> str:
        if v not in GENDERS:
            raise ValueError(f"gender must be one of {sorted(GENDERS)}")
        return v

    @field_validator("pref_gender")
    @classmethod
    def _pref(cls, v: str) -> str:
        if v not in PREFS:
            raise ValueError(f"pref_gender must be one of {sorted(PREFS)}")
        return v

    @field_validator("birthdate")
    @classmethod
    def _adult(cls, v: date) -> date:
        today = date.today()
        age = today.year - v.year - ((today.month, today.day) < (v.month, v.day))
        if age < 18:
            raise ValueError("must be at least 18")
        if age > 120:
            raise ValueError("invalid birthdate")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


def public_user(row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "birthdate": row["birthdate"].isoformat(),
        "gender": row["gender"],
        "pref_gender": row["pref_gender"],
        "pref_min_age": row["pref_min_age"],
        "pref_max_age": row["pref_max_age"],
        "pref_radius_km": row["pref_radius_km"],
        "bio": row["bio"],
        "photo_url": row["photo_url"],
        "lat": row["lat"],
        "lng": row["lng"],
    }


@router.post("/signup", status_code=201)
async def signup(body: SignupIn):
    photo_url = f"/api/avatar/{body.name}.svg"
    try:
        row = await db.pool.fetchrow(
            "INSERT INTO users (email, password_hash, name, birthdate, gender, "
            " pref_gender, bio, photo_url, lat, lng) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) RETURNING *",
            body.email.lower(),
            hash_password(body.password),
            body.name,
            body.birthdate,
            body.gender,
            body.pref_gender,
            body.bio,
            photo_url,
            body.lat,
            body.lng,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(status_code=409, detail="Email already registered")

    user = dict(row)
    # Personalize the avatar with the real id so seeds/names don't collide.
    user["photo_url"] = f"/api/avatar/{row['id']}-{body.name}.svg"
    await db.pool.execute(
        "UPDATE users SET photo_url=$1 WHERE id=$2", user["photo_url"], row["id"]
    )
    await cache.put_profile(user)
    if body.lat is not None and body.lng is not None:
        await cache.put_location(row["id"], body.lng, body.lat)

    return {"token": create_token(row["id"]), "user": public_user(user)}


@router.post("/login")
async def login(body: LoginIn):
    row = await db.pool.fetchrow(
        "SELECT * FROM users WHERE email=$1", body.email.lower()
    )
    if row is None or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"token": create_token(row["id"]), "user": public_user(row)}
