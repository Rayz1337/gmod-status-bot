from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class BotConfig:
    discord_token: str
    server_host: str
    server_port: int
    update_interval: int
    live_status_interval: int
    query_timeout: float
    status_channel_id: int | None
    live_status_channel_id: int | None
    guild_id: int | None
    log_channel_id: int | None = None
    rules_channel_id: int | None = None
    rules_role_id: int | None = None
    vk_token: str = ""
    vk_domain: str = "rpwayzer"
    vk_channel_id: int | None = None
    vk_ping_everyone: bool = True
    vk_poll_interval: int = 60
    extra_guild_ids: tuple[int, ...] = ()
    promo_allowed_user_ids: tuple[int, ...] = ()
    commands_channel_id: int | None = None
    enable_stats: bool = False

    @property
    def server_address(self) -> str:
        return f"{self.server_host}:{self.server_port}"


def _parse_optional_int(value: str | None, name: str) -> int | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    try:
        return int(stripped)
    except ValueError as exc:
        raise ValueError(f"Переменная {name} должна быть целым числом, получено: {value!r}") from exc


def _parse_interval(value: str | None, default: int, name: str) -> int:
    raw = (value or str(default)).strip() or str(default)
    try:
        return max(15, int(raw))
    except ValueError as exc:
        raise ValueError(f"Некорректный {name}: {raw!r}") from exc


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "da", "да", "on"}


def _parse_int_list(value: str | None, name: str) -> tuple[int, ...]:
    if value is None or not value.strip():
        return ()
    result: list[int] = []
    for part in value.split(","):
        stripped = part.strip()
        if not stripped:
            continue
        try:
            result.append(int(stripped))
        except ValueError as exc:
            raise ValueError(f"Элемент в {name} должен быть целым числом, получено: {part!r}") from exc
    return tuple(dict.fromkeys(result))


def load_config(env_path: Path | None = None, *, require_token: bool = True) -> BotConfig:
    load_dotenv(dotenv_path=env_path or (BASE_DIR / ".env"))

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if require_token and (not token or token == "PUT_YOUR_DISCORD_BOT_TOKEN_HERE"):
        raise ValueError(
            "Не указан DISCORD_TOKEN. Откройте файл .env и вставьте токен вашего Discord-бота."
        )

    host = os.getenv("GMOD_SERVER_HOST", "46.174.54.203").strip() or "46.174.54.203"
    port_raw = os.getenv("GMOD_SERVER_PORT", "27015").strip() or "27015"
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ValueError(f"Некорректный GMOD_SERVER_PORT: {port_raw!r}") from exc
    if not (1 <= port <= 65535):
        raise ValueError(f"GMOD_SERVER_PORT должен быть от 1 до 65535, получено: {port}")

    update_interval = _parse_interval(os.getenv("UPDATE_INTERVAL"), 60, "UPDATE_INTERVAL")
    live_status_interval = _parse_interval(
        os.getenv("LIVE_STATUS_INTERVAL"), 300, "LIVE_STATUS_INTERVAL"
    )

    timeout_raw = os.getenv("QUERY_TIMEOUT", "5.0").strip() or "5.0"
    try:
        query_timeout = max(1.0, float(timeout_raw))
    except ValueError as exc:
        raise ValueError(f"Некорректный QUERY_TIMEOUT: {timeout_raw!r}") from exc

    status_channel_id = _parse_optional_int(os.getenv("STATUS_CHANNEL_ID"), "STATUS_CHANNEL_ID")
    live_status_channel_id = _parse_optional_int(
        os.getenv("LIVE_STATUS_CHANNEL_ID"), "LIVE_STATUS_CHANNEL_ID"
    )
    log_channel_id = _parse_optional_int(os.getenv("LOG_CHANNEL_ID"), "LOG_CHANNEL_ID")
    rules_channel_id = _parse_optional_int(os.getenv("RULES_CHANNEL_ID"), "RULES_CHANNEL_ID")
    rules_role_id = _parse_optional_int(os.getenv("RULES_ROLE_ID"), "RULES_ROLE_ID")
    vk_token = os.getenv("VK_TOKEN", "").strip()
    vk_domain = os.getenv("VK_DOMAIN", "rpwayzer").strip() or "rpwayzer"
    vk_channel_id = _parse_optional_int(os.getenv("VK_CHANNEL_ID"), "VK_CHANNEL_ID")
    vk_ping_everyone = _parse_bool(os.getenv("VK_PING_EVERYONE"), True)
    vk_poll_interval = _parse_interval(os.getenv("VK_POLL_INTERVAL"), 60, "VK_POLL_INTERVAL")
    guild_id = _parse_optional_int(os.getenv("GUILD_ID"), "GUILD_ID")
    extra_guild_ids = _parse_int_list(os.getenv("EXTRA_GUILD_IDS"), "EXTRA_GUILD_IDS")
    promo_allowed_user_ids = _parse_int_list(
        os.getenv("PROMO_ALLOWED_USER_IDS"), "PROMO_ALLOWED_USER_IDS"
    )
    commands_channel_id = _parse_optional_int(
        os.getenv("COMMANDS_CHANNEL_ID"), "COMMANDS_CHANNEL_ID"
    )
    enable_stats = _parse_bool(os.getenv("ENABLE_STATS"), False)

    return BotConfig(
        discord_token=token,
        server_host=host,
        server_port=port,
        update_interval=update_interval,
        live_status_interval=live_status_interval,
        query_timeout=query_timeout,
        status_channel_id=status_channel_id,
        live_status_channel_id=live_status_channel_id,
        log_channel_id=log_channel_id,
        rules_channel_id=rules_channel_id,
        rules_role_id=rules_role_id,
        vk_token=vk_token,
        vk_domain=vk_domain,
        vk_channel_id=vk_channel_id,
        vk_ping_everyone=vk_ping_everyone,
        vk_poll_interval=vk_poll_interval,
        guild_id=guild_id,
        extra_guild_ids=extra_guild_ids,
        promo_allowed_user_ids=promo_allowed_user_ids,
        commands_channel_id=commands_channel_id,
        enable_stats=enable_stats,
    )
