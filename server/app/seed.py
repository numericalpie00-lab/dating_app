"""Seed demo users around San Francisco.

    python -m app.seed [count]

Every user's password is "password123". Also creates demo@ember.app for a
guaranteed login. Idempotent: skips emails that already exist.
"""

import asyncio
import random
import sys
from datetime import date

from . import cache, db
from .auth import hash_password

FIRST = {
    "woman": ["Ava", "Mia", "Zoe", "Ivy", "Lena", "Nora", "Ruby", "Sasha",
              "Cleo", "Daria", "Elif", "Freya", "Gita", "Hana", "Iris", "June"],
    "man": ["Leo", "Max", "Kai", "Eli", "Noah", "Owen", "Reza", "Sam",
            "Theo", "Umar", "Vince", "Wes", "Xavi", "Yuri", "Zane", "Aldo"],
    "nonbinary": ["Alex", "Rowan", "Sage", "Kit", "Ari", "Ren", "Sky", "Nico"],
}
BIOS = [
    "Weekend hikes, weekday espresso.",
    "Will beat you at ping pong, then buy you tacos.",
    "Plant parent (34 and counting).",
    "Amateur chef, professional snacker.",
    "Looking for someone to share playlists with.",
    "Climbing gym regular. Belay certified, emotionally available.",
    "Dog person. The dog gets a vote.",
    "Bookstore lurker, trivia night menace.",
    "I make a great paella and mediocre puns.",
    "Sunset chaser, ocean swimmer.",
    "Vinyl collector with questionable taste.",
    "Fluent in sarcasm and Python.",
]

# Central SF; users are scattered within roughly 25 km.
SF = (37.7749, -122.4194)


async def seed(count: int = 200) -> None:
    await db.connect()
    await cache.connect()
    rng = random.Random(42)
    pwhash = hash_password("password123")

    async def create(email, name, gender, pref, birthdate, bio, lat, lng):
        existing = await db.pool.fetchval(
            "SELECT id FROM users WHERE email=$1", email
        )
        if existing:
            return None
        row = await db.pool.fetchrow(
            "INSERT INTO users (email, password_hash, name, birthdate, gender, "
            " pref_gender, bio, photo_url, lat, lng) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,'',$8,$9) RETURNING *",
            email, pwhash, name, birthdate, gender, pref, bio, lat, lng,
        )
        user = dict(row)
        user["photo_url"] = f"/api/avatar/{row['id']}-{name}.svg"
        await db.pool.execute(
            "UPDATE users SET photo_url=$1 WHERE id=$2", user["photo_url"], row["id"]
        )
        await cache.put_profile(user)
        await cache.put_location(row["id"], lng, lat)
        return row["id"]

    demo_id = await create(
        "demo@ember.app", "Demo", "nonbinary", "everyone",
        date(1995, 6, 15), "Just here to try the app.", SF[0], SF[1],
    )
    if demo_id:
        print(f"created demo@ember.app (id={demo_id})")

    created = 0
    for i in range(count):
        gender = rng.choices(
            ["woman", "man", "nonbinary"], weights=[46, 46, 8]
        )[0]
        name = rng.choice(FIRST[gender])
        email = f"{name.lower()}{i}@example.com"
        pref = rng.choices(
            {"woman": ["man", "everyone", "woman"],
             "man": ["woman", "everyone", "man"],
             "nonbinary": ["everyone", "nonbinary", "woman"]}[gender],
            weights=[70, 20, 10],
        )[0]
        birthdate = date(
            rng.randint(1975, 2007), rng.randint(1, 12), rng.randint(1, 28)
        )
        lat = SF[0] + rng.uniform(-0.22, 0.22)
        lng = SF[1] + rng.uniform(-0.28, 0.28)
        if await create(email, name, gender, pref, birthdate,
                        rng.choice(BIOS), lat, lng):
            created += 1

    print(f"seeded {created} users (of {count} requested)")
    await cache.disconnect()
    await db.disconnect()


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    asyncio.run(seed(n))
