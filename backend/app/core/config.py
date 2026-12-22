from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": .env is shared with docker compose, which reads the
    # sprite service's SPRITES_* settings from it; they aren't the API's.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 43200  # 30 days

    # Set to true in local .env for Swagger UI; always false in production
    debug: bool = False

    # Update notification
    app_version: str = "1.0.0"
    notify_update_secret: str = ""
    firebase_service_account_json: str = "{}"

    # Structured logging — Loki push endpoint (Docker internal default)
    loki_url: str = "http://loki:3100"

    # Public scheme + host the API is reached at, e.g. https://poketeamdex.duckdns.org.
    # Used for the absolute navigation URLs in /pokemon responses (moves_url,
    # varieties_url, resolved_url, …). Behind a TLS-terminating reverse proxy
    # the request itself arrives as plain http, so set this in production.
    # Empty = derive from the incoming request (fine for local dev).
    public_base_url: str = ""

    # Self-hosted sprite service (#244, #358), e.g. http://sprites:8010 inside
    # the compose network. When set, /resolved, /varieties and /forms take
    # their SpriteUrlsFull from it on every response. Empty, or the service
    # unreachable → the resolver's own upstream URLs (logged).
    sprite_service_url: str = ""
    sprite_service_timeout: float = 2.0

    # Neon usage monitor (#558): checks the project's usage for the billing
    # period through Neon's API and alerts on Discord as it nears the free
    # plan's limits. Off unless both the key (scoped to the project) and the
    # project ID are set. The API's calls don't wake the database.
    neon_api_key: str = ""
    neon_project_id: str = ""
    neon_api_url: str = "https://console.neon.tech/api/v2"
    neon_check_interval_s: int = 900
    neon_alert_pct: float = 50
    neon_switch_pct: float = 90
    # Free plan: 5 GB of data transfer out a month. Compute is compared with
    # Neon's compute_time_seconds in its own unit; 0 = don't check compute.
    neon_transfer_limit_bytes: int = 5_000_000_000
    neon_compute_limit_seconds: int = 360_000

    # Discord webhook for the API's own alerts (Neon usage, #558). Empty =
    # alerts are only logged. May be the same webhook as the sprite service's.
    discord_webhook_url: str = ""

    # Where the API keeps what it must remember across restarts about its
    # database: which one is active (#559), billing period, alerts sent
    # (#558). Mount a volume here.
    db_state_path: str = "/state/database.json"

    # The local Postgres (the backup stack's backup-db, asyncpg form) the API
    # can switch to when Neon is unavailable (#559). Empty = switching off.
    local_database_url: str = ""

    # Automatic failover (#561): at NEON_SWITCH_PCT the monitor copies Neon
    # to the local database and switches; after the reset it copies back.
    # A quota error from Neon moves the API to the local copy as it is.
    db_auto_switch: bool = True

    # The backup runner's dump folder (mount it read-only), to tell how old
    # the local copy is when the API moves to it without copying (#561):
    # its .last_success file, else the newest dump. Empty = unknown.
    backup_dir: str = ""


settings = Settings()
