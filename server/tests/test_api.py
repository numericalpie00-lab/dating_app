import asyncio
import json
import time

import httpx


def _signup(client, base, email, name, gender, pref, lat=37.77, lng=-122.42):
    r = client.post(
        base + "/api/auth/signup",
        json={
            "email": email,
            "password": "password123",
            "name": name,
            "birthdate": "1995-05-20",
            "gender": gender,
            "pref_gender": pref,
            "bio": f"{name}'s bio",
            "lat": lat,
            "lng": lng,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_signup_login_me(server):
    with httpx.Client(timeout=10) as client:
        data = _signup(client, server, "alice@test.com", "Alice", "woman", "man")
        assert data["user"]["name"] == "Alice"
        assert data["user"]["photo_url"].endswith("Alice.svg")

        dup = client.post(
            server + "/api/auth/signup",
            json={
                "email": "alice@test.com",
                "password": "password123",
                "name": "Alice2",
                "birthdate": "1995-05-20",
                "gender": "woman",
            },
        )
        assert dup.status_code == 409

        r = client.post(
            server + "/api/auth/login",
            json={"email": "alice@test.com", "password": "password123"},
        )
        assert r.status_code == 200
        token = r.json()["token"]

        bad = client.post(
            server + "/api/auth/login",
            json={"email": "alice@test.com", "password": "wrongpass"},
        )
        assert bad.status_code == 401

        me = client.get(server + "/api/me", headers=_auth(token))
        assert me.status_code == 200
        assert me.json()["email"] == "alice@test.com"

        anon = client.get(server + "/api/me")
        assert anon.status_code == 401


def test_underage_rejected(server):
    with httpx.Client(timeout=10) as client:
        r = client.post(
            server + "/api/auth/signup",
            json={
                "email": "kid@test.com",
                "password": "password123",
                "name": "Kid",
                "birthdate": "2015-01-01",
                "gender": "man",
            },
        )
        assert r.status_code == 422


def test_recommendations_respect_prefs_and_swipes(server):
    with httpx.Client(timeout=10) as client:
        bob = _signup(client, server, "bob@test.com", "Bob", "man", "woman")
        cara = _signup(client, server, "cara@test.com", "Cara", "woman", "man")
        dan = _signup(client, server, "dan@test.com", "Dan", "man", "woman")

        r = client.get(
            server + "/api/recommendations", headers=_auth(bob["token"])
        )
        assert r.status_code == 200
        ids = {p["id"] for p in r.json()["profiles"]}
        assert cara["user"]["id"] in ids          # matching pref
        assert dan["user"]["id"] not in ids       # bob prefers women
        assert bob["user"]["id"] not in ids       # never yourself
        card = [p for p in r.json()["profiles"] if p["id"] == cara["user"]["id"]][0]
        assert card["distance_km"] is not None

        # After swiping Cara she must never be recommended again.
        r = client.post(
            server + "/api/swipes",
            json={"target_id": cara["user"]["id"], "liked": False},
            headers=_auth(bob["token"]),
        )
        assert r.status_code == 200
        r = client.get(
            server + "/api/recommendations", headers=_auth(bob["token"])
        )
        assert cara["user"]["id"] not in {p["id"] for p in r.json()["profiles"]}


def test_mutual_like_creates_match_and_chat(server):
    with httpx.Client(timeout=10) as client:
        eve = _signup(client, server, "eve@test.com", "Eve", "woman", "man")
        finn = _signup(client, server, "finn@test.com", "Finn", "man", "woman")
        eve_id, finn_id = eve["user"]["id"], finn["user"]["id"]

        r = client.post(
            server + "/api/swipes",
            json={"target_id": finn_id, "liked": True},
            headers=_auth(eve["token"]),
        )
        assert r.status_code == 200
        assert r.json()["matched"] is False  # one-sided so far

        r = client.post(
            server + "/api/swipes",
            json={"target_id": eve_id, "liked": True},
            headers=_auth(finn["token"]),
        )
        body = r.json()
        assert body["matched"] is True
        assert body["match"]["id"] > 0
        match_id = body["match"]["id"]

        # Duplicate swipe is idempotent, still reports the match.
        r = client.post(
            server + "/api/swipes",
            json={"target_id": eve_id, "liked": True},
            headers=_auth(finn["token"]),
        )
        assert r.json() == {"matched": True, "duplicate": True, "match": None}

        # Both sides see the match.
        for who, other_name in ((eve, "Finn"), (finn, "Eve")):
            r = client.get(server + "/api/matches", headers=_auth(who["token"]))
            matches = r.json()["matches"]
            assert [m["other"]["name"] for m in matches] == [other_name]
            assert matches[0]["id"] == match_id

        # Chat: Eve -> Finn, then history is visible to both, ordered.
        r = client.post(
            server + f"/api/matches/{match_id}/messages",
            json={"body": "hey Finn!"},
            headers=_auth(eve["token"]),
        )
        assert r.status_code == 201
        r = client.post(
            server + f"/api/matches/{match_id}/messages",
            json={"body": "hey Eve!"},
            headers=_auth(finn["token"]),
        )
        assert r.status_code == 201

        r = client.get(
            server + f"/api/matches/{match_id}/messages",
            headers=_auth(finn["token"]),
        )
        bodies = [m["body"] for m in r.json()["messages"]]
        assert bodies == ["hey Finn!", "hey Eve!"]

        # A third user cannot read the conversation.
        gus = _signup(client, server, "gus@test.com", "Gus", "man", "everyone")
        r = client.get(
            server + f"/api/matches/{match_id}/messages",
            headers=_auth(gus["token"]),
        )
        assert r.status_code == 403


def test_swipes_are_persisted_by_batcher(server):
    import asyncpg

    with httpx.Client(timeout=10) as client:
        h = _signup(client, server, "hana@test.com", "Hana", "woman", "everyone")
        i = _signup(client, server, "iggy@test.com", "Iggy", "man", "everyone")
        client.post(
            server + "/api/swipes",
            json={"target_id": i["user"]["id"], "liked": True},
            headers=_auth(h["token"]),
        )

    async def fetch():
        conn = await asyncpg.connect(
            "postgresql://dating:dating@localhost:5432/dating_test"
        )
        deadline = time.time() + 5
        while time.time() < deadline:  # write-behind flush is async
            row = await conn.fetchrow(
                "SELECT liked FROM swipes WHERE swiper_id=$1 AND target_id=$2",
                h["user"]["id"],
                i["user"]["id"],
            )
            if row:
                await conn.close()
                return row["liked"]
            await asyncio.sleep(0.1)
        await conn.close()
        return None

    assert asyncio.run(fetch()) is True


def test_websocket_receives_match_and_message_events(server):
    import websockets.sync.client as ws_client

    with httpx.Client(timeout=10) as client:
        jo = _signup(client, server, "jo@test.com", "Jo", "woman", "everyone")
        kai = _signup(client, server, "kai@test.com", "Kai", "man", "everyone")

        ws_url = server.replace("http://", "ws://") + "/ws?token=" + jo["token"]
        with ws_client.connect(ws_url) as ws:
            # Kai likes Jo, Jo likes Kai -> Jo's socket gets a match event.
            client.post(
                server + "/api/swipes",
                json={"target_id": jo["user"]["id"], "liked": True},
                headers=_auth(kai["token"]),
            )
            r = client.post(
                server + "/api/swipes",
                json={"target_id": kai["user"]["id"], "liked": True},
                headers=_auth(jo["token"]),
            )
            match_id = r.json()["match"]["id"]

            event = json.loads(ws.recv(timeout=5))
            assert event["type"] == "match"
            assert event["match_id"] == match_id
            assert event["with"]["name"] == "Kai"

            # Kai sends a message -> Jo's socket receives it live.
            client.post(
                server + f"/api/matches/{match_id}/messages",
                json={"body": "hi jo"},
                headers=_auth(kai["token"]),
            )
            event = json.loads(ws.recv(timeout=5))
            assert event["type"] == "message"
            assert event["message"]["body"] == "hi jo"
            assert event["message"]["sender_id"] == kai["user"]["id"]


def test_rejected_swipe_validation(server):
    with httpx.Client(timeout=10) as client:
        lou = _signup(client, server, "lou@test.com", "Lou", "man", "everyone")
        r = client.post(
            server + "/api/swipes",
            json={"target_id": lou["user"]["id"], "liked": True},
            headers=_auth(lou["token"]),
        )
        assert r.status_code == 400  # cannot swipe yourself
