from __future__ import annotations

import asyncio

from config import load_config
from gmod_query import fetch_server_status, format_duration


async def main() -> None:
    config = load_config(require_token=False)
    status = await fetch_server_status(
        host=config.server_host,
        port=config.server_port,
        timeout=config.query_timeout,
        include_players=True,
    )

    if not status.online:
        print(f"Сервер {status.address} недоступен: {status.error}")
        return

    print(f"Сервер: {status.server_name}")
    print(f"IP: {status.address}")
    print(f"Карта: {status.map_name}")
    print(f"Режим: {status.game_mode}")
    print(f"Онлайн: {status.player_count}/{status.max_players} (ботов: {status.bot_count})")
    print(f"Пинг: {status.ping_ms} мс")

    if status.players:
        print("\nИгроки:")
        for idx, player in enumerate(status.players, start=1):
            print(f"  {idx:>2}. {player.name} ({format_duration(player.duration_seconds)})")


if __name__ == "__main__":
    asyncio.run(main())
