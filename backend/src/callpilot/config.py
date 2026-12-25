import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

DEFAULT_ALLOWED_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")

DEFAULT_RING_TIMEOUT_SECONDS = 30

ProviderMode = Literal["real", "fake"]


@dataclass(frozen=True)
class Settings:
    database_url: str
    provider_mode: ProviderMode
    sarvam_api_key: str | None
    allowed_origins: tuple[str, ...]
    cookie_secure: bool
    session_ttl_hours: int
    seed_password: str | None
    dev_outbox_enabled: bool = True
    ring_timeout_seconds: int = DEFAULT_RING_TIMEOUT_SECONDS
    demo_clock_offset_minutes: int | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        return cls(
            database_url=env.get("CALLPILOT_DATABASE_URL", "sqlite:///./callpilot.db"),
            provider_mode=_parse_provider_mode(env.get("CALLPILOT_PROVIDERS", "real")),
            sarvam_api_key=env.get("SARVAM_API_KEY") or None,
            allowed_origins=_parse_origins(env.get("CALLPILOT_ALLOWED_ORIGINS")),
            cookie_secure=env.get("CALLPILOT_COOKIE_SECURE", "false").lower() == "true",
            session_ttl_hours=int(env.get("CALLPILOT_SESSION_TTL_HOURS", "8")),
            seed_password=env.get("CALLPILOT_SEED_PASSWORD") or None,
            dev_outbox_enabled=_parse_flag("CALLPILOT_DEV_OUTBOX", env.get("CALLPILOT_DEV_OUTBOX")),
            ring_timeout_seconds=int(
                env.get("CALLPILOT_RING_TIMEOUT_SECONDS") or DEFAULT_RING_TIMEOUT_SECONDS
            ),
            demo_clock_offset_minutes=_parse_offset(env.get("CALLPILOT_DEMO_CLOCK_OFFSET")),
        )


def _parse_provider_mode(raw: str) -> ProviderMode:
    if raw not in ("real", "fake"):
        raise ValueError(f"CALLPILOT_PROVIDERS must be 'real' or 'fake', got '{raw}'")
    return raw


def _parse_offset(raw: str | None) -> int | None:
    if raw is None or raw.strip() == "":
        return None
    try:
        return int(raw.strip())
    except ValueError:
        raise ValueError(
            f"CALLPILOT_DEMO_CLOCK_OFFSET must be a whole number of minutes, got '{raw}'"
        ) from None


def _parse_flag(name: str, raw: str | None) -> bool:
    if raw is None or raw.strip() == "":
        return True
    value = raw.strip().lower()
    if value in ("true", "1", "on", "yes"):
        return True
    if value in ("false", "0", "off", "no"):
        return False
    raise ValueError(f"{name} must be 'true' or 'false', got '{raw}'")


def _parse_origins(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return DEFAULT_ALLOWED_ORIGINS
    return tuple(origin.strip() for origin in raw.split(",") if origin.strip())
