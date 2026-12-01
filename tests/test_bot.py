from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from bot import GModStatusBot
from config import BotConfig, load_config
from embeds import (
    build_live_status_embed,
    build_players_embed,
    build_presence_text,
    build_status_embed,
)
from gmod_query import (
    ServerPlayer,
    ServerStatus,
    clean_server_name,
    fetch_server_status,
    format_duration,
    format_hms,
)


def test_format_duration_and_hms() -> None:
    assert format_duration(45) == "45с"
    assert format_duration(125) == "2м"
    assert format_duration(3665) == "1ч 1м"
    assert format_duration(-5) == "0с"
    assert format_hms(3 * 3600 + 18 * 60 + 30) == "03:18:30"
    assert format_hms(21 * 60 + 9) == "00:21:09"
    assert clean_server_name("📌 WayZer's Role Play | Быстрая загрузка 🎮") == "WayZer's Role Play | Быстрая загрузка"


def test_load_config_defaults_and_token_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("GMOD_SERVER_HOST", raising=False)
    monkeypatch.delenv("GMOD_SERVER_PORT", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text("DISCORD_TOKEN=PUT_YOUR_DISCORD_BOT_TOKEN_HERE\n", encoding="utf-8")

    with pytest.raises(ValueError, match="DISCORD_TOKEN"):
        load_config(env_path=env_file, require_token=True)

    cfg = load_config(env_path=env_file, require_token=False)
    assert cfg.server_host == "46.174.54.203"
    assert cfg.server_port == 27015
    assert cfg.server_address == "46.174.54.203:27015"
    assert cfg.live_status_interval == 300
    assert cfg.live_status_channel_id is None


def test_fetch_server_status_online_with_players() -> None:
    fake_info = SimpleNamespace(
        server_name="Test GMod RP",
        map_name="rp_bangclaw",
        game="DarkRP",
        player_count=2,
        max_players=128,
        bot_count=0,
        ping=0.025,
        password_protected=False,
    )
    fake_players = [
        SimpleNamespace(name="Alice", score=10, duration=120.0),
        SimpleNamespace(name="Bob", score=5, duration=600.0),
    ]

    with (
        patch("gmod_query.a2s.ainfo", new=AsyncMock(return_value=fake_info)),
        patch("gmod_query.a2s.aplayers", new=AsyncMock(return_value=fake_players)),
    ):
        status = asyncio.run(
            fetch_server_status("46.174.54.203", 27015, timeout=3.0, include_players=True)
        )

    assert status.online is True
    assert status.server_name == "Test GMod RP"
    assert status.player_count == 2
    assert status.max_players == 128
    assert status.ping_ms == 25
    assert [p.name for p in status.players] == ["Bob", "Alice"]


def test_fetch_server_status_timeout_returns_offline() -> None:
    with patch("gmod_query.a2s.ainfo", new=AsyncMock(side_effect=asyncio.TimeoutError())):
        status = asyncio.run(fetch_server_status("46.174.54.203", 27015, timeout=1.0))

    assert status.online is False
    assert status.address == "46.174.54.203:27015"
    assert status.error is not None


def test_fetch_server_status_keeps_online_if_aplayers_fails() -> None:
    fake_info = SimpleNamespace(
        server_name="Test GMod RP",
        map_name="rp_bangclaw",
        game="DarkRP",
        player_count=5,
        max_players=64,
        bot_count=1,
        ping=0.03,
        password_protected=False,
    )

    with (
        patch("gmod_query.a2s.ainfo", new=AsyncMock(return_value=fake_info)),
        patch("gmod_query.a2s.aplayers", new=AsyncMock(side_effect=RuntimeError("rate limited"))),
    ):
        status = asyncio.run(
            fetch_server_status("46.174.54.203", 27015, include_players=True)
        )

    assert status.online is True
    assert status.player_count == 5
    assert status.players == ()


def test_embeds_and_presence_formatting() -> None:
    online_status = ServerStatus(
        online=True,
        address="46.174.54.203:27015",
        server_name="📌 WayZer's Role Play | Быстрая загрузка 🎮",
        map_name="rp_bangclaw",
        game_mode="DarkRP",
        player_count=16,
        max_players=128,
        bot_count=0,
        ping_ms=26,
        players=(
            ServerPlayer(name="p.drilla", score=0, duration_seconds=11910),
            ServerPlayer(name="Merid", score=0, duration_seconds=8426),
            ServerPlayer(name="WayZer", score=0, duration_seconds=7189),
            ServerPlayer(name="зезик", score=0, duration_seconds=4749),
        ),
    )

    assert build_presence_text(online_status) == "16 / 128 | WayZer's Role Play | Быстрая загрузка"

    status_embed = build_status_embed(online_status)
    assert status_embed.title == "WayZer's Role Play | Быстрая загрузка"
    desc = status_embed.description or ""
    assert "📈 **Текущий онлайн:** `16 / 128`" in desc
    assert "🏆 **Топ-10 активных сессий**" in desc
    assert "🥇 **p.drilla** - *03:18:30*" in desc
    assert "4️⃣ **зезик** - *01:19:09*" in desc
    assert status_embed.footer.text == "Запрошено"
    assert status_embed.thumbnail.url == "attachment://logo.png"

    players_embed = build_players_embed(online_status)
    assert "16/128" in (players_embed.title or "")
    assert "p.drilla" in (players_embed.description or "")

    live_embed = build_live_status_embed(online_status)
    assert live_embed.author.name == "Мониторинг сервера"
    assert live_embed.author.icon_url == "attachment://logo.png"
    assert live_embed.title == "WayZer's Role Play | Быстрая загрузка"
    assert live_embed.description == "**Онлайн:** `16 / 128`"
    assert live_embed.footer.text == "Обновлено"

    offline_status = ServerStatus(online=False, address="46.174.54.203:27015", error="Timeout")
    assert "оффлайн" in build_presence_text(offline_status).lower()
    assert "недоступен" in (build_status_embed(offline_status).title or "").lower()
    assert "оффлайн" in (build_live_status_embed(offline_status).description or "").lower()


def test_bot_registers_slash_commands() -> None:
    cfg = BotConfig(
        discord_token="dummy-token",
        server_host="46.174.54.203",
        server_port=27015,
        update_interval=60,
        live_status_interval=300,
        query_timeout=5.0,
        status_channel_id=None,
        live_status_channel_id=None,
        guild_id=None,
    )
    bot = GModStatusBot(cfg)
    command_names = {cmd.name for cmd in bot.tree.get_commands()}
    assert command_names == {"online", "players"}
