from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import a2s


@dataclass(frozen=True)
class ServerPlayer:
    name: str
    score: int
    duration_seconds: float


@dataclass(frozen=True)
class ServerStatus:
    online: bool
    address: str
    server_name: str = ""
    map_name: str = ""
    game_mode: str = ""
    player_count: int = 0
    max_players: int = 0
    bot_count: int = 0
    ping_ms: int = 0
    password_protected: bool = False
    players: tuple[ServerPlayer, ...] = field(default_factory=tuple)
    error: str | None = None


def format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}ч {minutes}м"
    if minutes > 0:
        return f"{minutes}м"
    return f"{secs}с"


def format_hms(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def clean_server_name(name: str) -> str:
    cleaned = name.strip("📌🎮 \t\r\n")
    return cleaned or name.strip()


async def fetch_server_status(
    host: str,
    port: int,
    timeout: float = 5.0,
    include_players: bool = False,
) -> ServerStatus:
    address_tuple = (host, port)
    address_str = f"{host}:{port}"

    try:
        info = await a2s.ainfo(address_tuple, timeout=timeout)
    except (asyncio.TimeoutError, TimeoutError):
        return ServerStatus(
            online=False,
            address=address_str,
            error="Сервер не ответил вовремя (таймаут).",
        )
    except OSError as exc:
        return ServerStatus(
            online=False,
            address=address_str,
            error=f"Сетевая ошибка: {exc}",
        )
    except Exception as exc:
        return ServerStatus(
            online=False,
            address=address_str,
            error=f"Ошибка опроса сервера: {exc}",
        )

    players_list: list[ServerPlayer] = []
    if include_players:
        try:
            raw_players = await a2s.aplayers(address_tuple, timeout=timeout)
            players_list = [
                ServerPlayer(
                    name=p.name.strip() or "Подключается...",
                    score=p.score,
                    duration_seconds=p.duration,
                )
                for p in raw_players
            ]
            players_list.sort(key=lambda p: p.duration_seconds, reverse=True)
        except Exception:
            # A2S_INFO succeeded; keep status online even if A2S_PLAYER failed/rate-limited.
            players_list = []

    return ServerStatus(
        online=True,
        address=address_str,
        server_name=info.server_name,
        map_name=info.map_name,
        game_mode=info.game or "Garry's Mod",
        player_count=info.player_count,
        max_players=info.max_players,
        bot_count=info.bot_count,
        ping_ms=round(info.ping * 1000),
        password_protected=bool(info.password_protected),
        players=tuple(players_list),
    )
