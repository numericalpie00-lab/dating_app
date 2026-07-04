import os


class Settings:
    database_url: str = os.environ.get(
        "DATABASE_URL", "postgresql://dating:dating@localhost:5432/dating"
    )
    redis_url: str = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    jwt_secret: str = os.environ.get("JWT_SECRET", "dev-secret-change-me")
    jwt_ttl_seconds: int = int(os.environ.get("JWT_TTL_SECONDS", 60 * 60 * 24 * 7))

    # Swipe write-behind batching: flush to Postgres when the buffer reaches
    # `swipe_flush_max` rows or every `swipe_flush_interval` seconds.
    swipe_flush_max: int = int(os.environ.get("SWIPE_FLUSH_MAX", 500))
    swipe_flush_interval: float = float(os.environ.get("SWIPE_FLUSH_INTERVAL", 0.25))

    # Per-user swipe rate limit (requests per second) to protect the hot path.
    swipe_rate_limit: int = int(os.environ.get("SWIPE_RATE_LIMIT", 25))

    # Recommendation feed
    rec_search_radius_km: float = float(os.environ.get("REC_SEARCH_RADIUS_KM", 100))
    rec_feed_ttl_seconds: int = int(os.environ.get("REC_FEED_TTL_SECONDS", 600))
    rec_candidate_batch: int = int(os.environ.get("REC_CANDIDATE_BATCH", 400))

    serve_static: bool = os.environ.get("SERVE_STATIC", "1") == "1"


settings = Settings()
