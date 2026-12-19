from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from audit_embeds import (
    build_bulk_message_delete_embed,
    build_member_ban_embed,
    build_member_join_embed,
    build_member_kick_embed,
    build_member_leave_embed,
    build_member_nick_embed,
    build_member_roles_embed,
    build_member_timeout_embed,
    build_member_unban_embed,
    build_message_delete_embed,
    build_message_edit_embed,
    build_role_create_embed,
    build_role_delete_embed,
    build_voice_join_embed,
    build_voice_leave_embed,
    build_voice_move_embed,
    format_voice_duration,
)
from bot import GModStatusBot, PlayersRefreshView, RulesNotifyView
from config import BotConfig, load_config
from embeds import (
    RULES_EMBED_TITLE,
    build_live_status_embed,
    build_players_embed,
    build_presence_text,
    build_promo_embed,
    build_rules_notify_embed,
    build_status_embed,
    build_vk_post_embed,
)
from gmod_query import (
    ServerPlayer,
    ServerStatus,
    clean_server_name,
    fetch_server_status,
    format_duration,
    format_hms,
)
from vk_feed import (
    VkPost,
    load_last_vk_post_id,
    normalize_vk_text,
    parse_vk_post,
    save_last_vk_post_id,
)


def _make_config(
    *,
    status_channel_id: int | None = None,
    live_status_channel_id: int | None = None,
    log_channel_id: int | None = None,
    rules_channel_id: int | None = None,
    rules_role_id: int | None = None,
    vk_token: str = "",
    vk_channel_id: int | None = None,
    vk_ping_everyone: bool = True,
    guild_id: int | None = None,
    promo_allowed_user_ids: tuple[int, ...] = (),
    commands_channel_id: int | None = None,
    enable_stats: bool = False,
) -> BotConfig:
    return BotConfig(
        discord_token="dummy-token",
        server_host="46.174.54.203",
        server_port=27015,
        update_interval=60,
        live_status_interval=300,
        query_timeout=5.0,
        status_channel_id=status_channel_id,
        live_status_channel_id=live_status_channel_id,
        log_channel_id=log_channel_id,
        rules_channel_id=rules_channel_id,
        rules_role_id=rules_role_id,
        vk_token=vk_token,
        vk_channel_id=vk_channel_id,
        vk_ping_everyone=vk_ping_everyone,
        guild_id=guild_id,
        promo_allowed_user_ids=promo_allowed_user_ids,
        commands_channel_id=commands_channel_id,
        enable_stats=enable_stats,
    )


def test_format_duration_and_hms() -> None:
    assert format_duration(45) == "45с"
    assert format_duration(125) == "2м"
    assert format_duration(3665) == "1ч 1м"
    assert format_duration(-5) == "0с"
    assert format_hms(3 * 3600 + 18 * 60 + 30) == "03:18:30"
    assert format_hms(21 * 60 + 9) == "00:21:09"
    assert (
        clean_server_name("📌 WayZer's Role Play | Быстрая загрузка 🎮")
        == "WayZer's Role Play | Быстрая загрузка"
    )
    assert clean_server_name("  📌🎮  ") == "📌🎮"


def test_load_config_defaults_and_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DISCORD_TOKEN",
        "GMOD_SERVER_HOST",
        "GMOD_SERVER_PORT",
        "UPDATE_INTERVAL",
        "LIVE_STATUS_INTERVAL",
        "QUERY_TIMEOUT",
        "STATUS_CHANNEL_ID",
        "LIVE_STATUS_CHANNEL_ID",
        "LOG_CHANNEL_ID",
        "RULES_CHANNEL_ID",
        "RULES_ROLE_ID",
        "VK_TOKEN",
        "VK_DOMAIN",
        "VK_CHANNEL_ID",
        "VK_PING_EVERYONE",
        "VK_POLL_INTERVAL",
        "GUILD_ID",
        "EXTRA_GUILD_IDS",
        "PROMO_ALLOWED_USER_IDS",
        "COMMANDS_CHANNEL_ID",
    ):
        monkeypatch.delenv(key, raising=False)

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
    assert cfg.extra_guild_ids == ()

    monkeypatch.setenv("EXTRA_GUILD_IDS", "111, 222, 111")
    cfg_extra = load_config(env_path=env_file, require_token=False)
    assert cfg_extra.extra_guild_ids == (111, 222)


def test_load_config_invalid_values(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"

    monkeypatch.setenv("GMOD_SERVER_PORT", "99999")
    with pytest.raises(ValueError, match="GMOD_SERVER_PORT"):
        load_config(env_path=env_file, require_token=False)

    monkeypatch.setenv("GMOD_SERVER_PORT", "27015")
    monkeypatch.setenv("UPDATE_INTERVAL", "abc")
    with pytest.raises(ValueError, match="UPDATE_INTERVAL"):
        load_config(env_path=env_file, require_token=False)

    monkeypatch.setenv("UPDATE_INTERVAL", "60")
    monkeypatch.setenv("STATUS_CHANNEL_ID", "not_an_int")
    with pytest.raises(ValueError, match="STATUS_CHANNEL_ID"):
        load_config(env_path=env_file, require_token=False)


def test_fetch_server_status_online_with_players() -> None:
    fake_info = SimpleNamespace(
        server_name="Test GMod RP",
        map_name="rp_bangclaw",
        game="DarkRP",
        player_count=3,
        max_players=128,
        bot_count=0,
        ping=0.025,
        password_protected=False,
    )
    fake_players = [
        SimpleNamespace(name="Alice", score=10, duration=120.0),
        SimpleNamespace(name="", score=0, duration=30.0),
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
    assert status.player_count == 3
    assert status.max_players == 128
    assert status.ping_ms == 25
    assert [p.name for p in status.players] == ["Bob", "Alice", "Подключается..."]


def test_fetch_server_status_errors_return_offline() -> None:
    with patch("gmod_query.a2s.ainfo", new=AsyncMock(side_effect=TimeoutError())):
        status = asyncio.run(fetch_server_status("46.174.54.203", 27015, timeout=1.0))

    assert status.online is False
    assert status.address == "46.174.54.203:27015"
    assert status.error is not None

    with patch("gmod_query.a2s.ainfo", new=AsyncMock(side_effect=OSError("unreachable"))):
        net_status = asyncio.run(fetch_server_status("46.174.54.203", 27015, timeout=1.0))

    assert net_status.online is False
    assert "Сетевая ошибка" in (net_status.error or "")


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
        status = asyncio.run(fetch_server_status("46.174.54.203", 27015, include_players=True))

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
    assert status_embed.footer.text is None
    assert status_embed.timestamp is None
    assert status_embed.thumbnail.url == "attachment://logo.png"

    players_embed = build_players_embed(online_status)
    assert "16/128" in (players_embed.title or "")
    assert "p.drilla" in (players_embed.description or "")
    assert players_embed.footer.text is None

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
    bot_disabled = GModStatusBot(_make_config())
    assert {cmd.name for cmd in bot_disabled.tree.get_commands()} == {
        "online",
        "players",
        "promo",
    }

    bot_enabled = GModStatusBot(_make_config(enable_stats=True))
    assert {cmd.name for cmd in bot_enabled.tree.get_commands()} == {
        "online",
        "players",
        "promo",
    }


def test_upsert_channel_message_creates_then_edits() -> None:
    bot = GModStatusBot(_make_config(status_channel_id=12345))
    sent_msg = SimpleNamespace(id=999)
    existing_msg = MagicMock()
    existing_msg.edit = AsyncMock()

    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock(return_value=sent_msg)
    channel.fetch_message = AsyncMock(return_value=existing_msg)

    async def empty_history(limit: int = 20):
        if False:
            yield None

    channel.history = empty_history
    bot.get_channel = MagicMock(return_value=channel)

    embed = build_live_status_embed(
        ServerStatus(
            online=True,
            address="46.174.54.203:27015",
            server_name="Test",
            player_count=1,
            max_players=10,
        ),
        icon_url=None,
    )

    msg_id = asyncio.run(bot._upsert_channel_message(12345, None, embed, None))
    assert msg_id == 999
    channel.send.assert_awaited_once()

    msg_id_after = asyncio.run(bot._upsert_channel_message(12345, msg_id, embed, None))
    assert msg_id_after == 999
    channel.fetch_message.assert_awaited_once_with(999)
    existing_msg.edit.assert_awaited_once()


def test_upsert_skips_slash_command_replies_and_status_loop_only_updates_presence() -> None:
    bot = GModStatusBot(_make_config(status_channel_id=12345, live_status_channel_id=67890))
    bot._connection.user = SimpleNamespace(id=777)  # type: ignore[assignment]

    slash_reply = MagicMock()
    slash_reply.author = SimpleNamespace(id=777)
    slash_reply.interaction_metadata = SimpleNamespace(id=1)
    slash_reply.edit = AsyncMock()

    sent_msg = SimpleNamespace(id=888)
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock(return_value=sent_msg)

    async def history_with_slash_reply(limit: int = 20):
        yield slash_reply

    channel.history = history_with_slash_reply
    bot.get_channel = MagicMock(return_value=channel)

    embed = build_live_status_embed(
        ServerStatus(online=True, address="46.174.54.203:27015", server_name="Test"),
        icon_url=None,
    )
    msg_id = asyncio.run(bot._upsert_channel_message(67890, None, embed, None))
    assert msg_id == 888
    slash_reply.edit.assert_not_awaited()
    channel.send.assert_awaited_once()

    # status_update_loop must only update bot presence, never edit STATUS_CHANNEL_ID
    bot.query_server = AsyncMock(  # type: ignore[method-assign]
        return_value=ServerStatus(
            online=True,
            address="46.174.54.203:27015",
            server_name="Test",
            player_count=8,
            max_players=128,
        )
    )
    bot.change_presence = AsyncMock()  # type: ignore[method-assign]
    bot._upsert_channel_message = AsyncMock()  # type: ignore[method-assign]

    asyncio.run(bot.status_update_loop.coro(bot))
    bot.change_presence.assert_awaited_once()
    bot._upsert_channel_message.assert_not_awaited()


def test_query_server_caches_and_coalesces_concurrent_player_queries() -> None:
    bot = GModStatusBot(_make_config())
    fake_status = ServerStatus(
        online=True,
        address="46.174.54.203:27015",
        server_name="Test",
        player_count=5,
        max_players=128,
    )

    async def slow_fetch(*args, **kwargs):
        await asyncio.sleep(0.02)
        return fake_status

    with patch("bot.fetch_server_status", side_effect=slow_fetch) as mock_fetch:
        async def run_both():
            r1, r2 = await asyncio.gather(
                bot.query_server(include_players=True),
                bot.query_server(include_players=True),
            )
            r3 = await bot.query_server(include_players=True)
            return r1, r2, r3

        r1, r2, r3 = asyncio.run(run_both())

    assert r1 == fake_status
    assert r2 == fake_status
    assert r3 == fake_status
    assert mock_fetch.await_count == 1


def test_players_refresh_button_enforces_cooldown() -> None:
    bot = GModStatusBot(_make_config())
    bot.query_server = AsyncMock(  # type: ignore[method-assign]
        return_value=ServerStatus(
            online=True,
            address="46.174.54.203:27015",
            server_name="Test",
            player_count=2,
            max_players=128,
        )
    )

    async def run_clicks():
        view = PlayersRefreshView(bot)

        def make_interaction():
            inter = MagicMock()
            inter.message = SimpleNamespace(id=55555)
            inter.user = SimpleNamespace(id=111)
            inter.response = MagicMock()
            inter.response.defer = AsyncMock()
            inter.response.send_message = AsyncMock()
            inter.edit_original_response = AsyncMock()
            return inter

        with patch("bot.time.monotonic", side_effect=[100.0, 102.0, 111.0]):
            first = make_interaction()
            await view.refresh_players.callback(first)
            first.response.defer.assert_awaited_once()
            first.edit_original_response.assert_awaited_once()

            second = make_interaction()
            await view.refresh_players.callback(second)
            second.response.defer.assert_not_awaited()
            second.edit_original_response.assert_not_awaited()
            second.response.send_message.assert_awaited_once()
            msg = second.response.send_message.await_args.args[0]
            assert "8 сек" in msg
            assert second.response.send_message.await_args.kwargs["ephemeral"] is True

            third = make_interaction()
            await view.refresh_players.callback(third)
            third.response.defer.assert_awaited_once()
            third.edit_original_response.assert_awaited_once()

    asyncio.run(run_clicks())
    assert bot.query_server.await_count == 2


def test_audit_embeds_formatting() -> None:
    assert format_voice_duration(45) == "45с"
    assert format_voice_duration(125) == "2м 05с"
    assert format_voice_duration(3725) == "1ч 02м 05с"

    author = SimpleNamespace(
        id=10,
        bot=False,
        display_name="Fr1drixNycshe",
        mention="<@10>",
        display_avatar=SimpleNamespace(url="https://example.com/a.png"),
    )
    mod = SimpleNamespace(id=20, mention="<@20>")
    channel = SimpleNamespace(id=30, mention="<#30>")

    msg = SimpleNamespace(author=author, channel=channel, content="привет", attachments=[], stickers=[])
    del_embed = build_message_delete_embed(msg, deleter=None)  # type: ignore[arg-type]
    assert del_embed.title == "🗑️ Сообщение удалено"
    assert {f.name: f.value for f in del_embed.fields}["Удалил"] == "Автор"

    del_mod_embed = build_message_delete_embed(msg, deleter=mod)  # type: ignore[arg-type]
    assert {f.name: f.value for f in del_mod_embed.fields}["Удалил"] == "<@20>"

    after_msg = SimpleNamespace(
        author=author,
        channel=channel,
        content="пока",
        attachments=[],
        stickers=[],
        jump_url="https://discord.com/channels/1/30/99",
    )
    edit_embed = build_message_edit_embed(msg, after_msg)  # type: ignore[arg-type]
    assert edit_embed.title == "✏️ Сообщение отредактировано"
    edit_fields = {f.name: f.value for f in edit_embed.fields}
    assert edit_fields["Было"] == "привет"
    assert edit_fields["Стало"] == "пока"

    role1 = SimpleNamespace(id=1, name="Moderator", mention="<@&1>")
    role2 = SimpleNamespace(id=2, name="Trusted", mention="<@&2>")
    roles_embed = build_member_roles_embed(
        author,  # type: ignore[arg-type]
        added_roles=[role1],  # type: ignore[list-item]
        removed_roles=[role2],  # type: ignore[list-item]
        moderator=mod,  # type: ignore[arg-type]
    )
    assert roles_embed.title == "🎭 Изменение ролей"
    roles_fields = {f.name: f.value for f in roles_embed.fields}
    assert roles_fields["Выданы"] == "<@&1>"
    assert roles_fields["Сняты"] == "<@&2>"

    role_del_embed = build_role_delete_embed(role1, deleter=None)  # type: ignore[arg-type]
    assert role_del_embed.title == "🗑️ Роль удалена"
    assert {f.name: f.value for f in role_del_embed.fields}["Удалил"] == "Неизвестно"

    vc1 = SimpleNamespace(id=101, mention="<#101>")
    vc2 = SimpleNamespace(id=102, mention="<#102>")
    assert build_voice_join_embed(author, vc1).title == "🔊 Вход в голос"  # type: ignore[arg-type]
    assert build_voice_leave_embed(author, vc1, duration_seconds=905).title == "🔇 Выход из голоса (15м 05с)"  # type: ignore[arg-type]
    move_embed = build_voice_move_embed(author, vc1, vc2)  # type: ignore[arg-type]
    assert move_embed.title == "🔄 Перемещение"
    assert {f.name: f.value for f in move_embed.fields}["В"] == "<#102>"


def test_voice_state_tracks_total_duration_across_moves() -> None:
    bot = GModStatusBot(_make_config(log_channel_id=1295805998333952050, guild_id=1))
    sent_embeds: list[discord.Embed] = []

    async def fake_send(guild, embed):
        sent_embeds.append(embed)

    bot._send_log_embed = fake_send  # type: ignore[method-assign]

    guild = SimpleNamespace(id=1)
    member = SimpleNamespace(
        id=99,
        bot=False,
        guild=guild,
        display_name="Player",
        mention="<@99>",
        display_avatar=SimpleNamespace(url="https://example.com/p.png"),
    )
    vc1 = SimpleNamespace(id=10, mention="<#10>")
    vc2 = SimpleNamespace(id=20, mention="<#20>")

    async def run_voice():
        with patch("bot.time.monotonic", side_effect=[1000.0, 1065.0]):
            await bot.on_voice_state_update(
                member,  # type: ignore[arg-type]
                SimpleNamespace(channel=None),  # type: ignore[arg-type]
                SimpleNamespace(channel=vc1),  # type: ignore[arg-type]
            )
            await bot.on_voice_state_update(
                member,  # type: ignore[arg-type]
                SimpleNamespace(channel=vc1),  # type: ignore[arg-type]
                SimpleNamespace(channel=vc2),  # type: ignore[arg-type]
            )
            await bot.on_voice_state_update(
                member,  # type: ignore[arg-type]
                SimpleNamespace(channel=vc2),  # type: ignore[arg-type]
                SimpleNamespace(channel=None),  # type: ignore[arg-type]
            )

    asyncio.run(run_voice())
    assert [e.title for e in sent_embeds] == [
        "🔊 Вход в голос",
        "🔄 Перемещение",
        "🔇 Выход из голоса (1м 05с)",
    ]


def test_message_role_listeners_call_log_sender() -> None:
    bot = GModStatusBot(_make_config(log_channel_id=1295805998333952050, guild_id=1))
    sent_embeds: list[discord.Embed] = []

    async def fake_send(guild, embed):
        sent_embeds.append(embed)

    bot._send_log_embed = fake_send  # type: ignore[method-assign]
    bot._find_audit_actor = AsyncMock(return_value=SimpleNamespace(id=50, mention="<@50>"))  # type: ignore[method-assign]

    guild = SimpleNamespace(id=1)
    user = SimpleNamespace(
        id=42,
        bot=False,
        display_name="User",
        mention="<@42>",
        display_avatar=SimpleNamespace(url="https://example.com/u.png"),
    )
    channel = SimpleNamespace(id=77, mention="<#77>")

    async def run_events():
        msg_before = SimpleNamespace(
            guild=guild, author=user, channel=channel, content="old", attachments=[], stickers=[]
        )
        msg_after = SimpleNamespace(
            guild=guild,
            author=user,
            channel=channel,
            content="new",
            attachments=[],
            stickers=[],
            jump_url="https://discord.com/channels/1/77/1",
        )
        await bot.on_message_edit(msg_before, msg_after)  # type: ignore[arg-type]
        await bot.on_message_delete(msg_before)  # type: ignore[arg-type]

        r1 = SimpleNamespace(id=1, name="RoleA", mention="<@&1>")
        r2 = SimpleNamespace(id=2, name="RoleB", mention="<@&2>")
        m_before = SimpleNamespace(
            guild=guild, id=42, display_name="User", mention="<@42>",
            display_avatar=SimpleNamespace(url="https://example.com/u.png"), roles=[r1]
        )
        m_after = SimpleNamespace(
            guild=guild, id=42, display_name="User", mention="<@42>",
            display_avatar=SimpleNamespace(url="https://example.com/u.png"), roles=[r2]
        )
        await bot.on_member_update(m_before, m_after)  # type: ignore[arg-type]
        await bot.on_guild_role_delete(SimpleNamespace(guild=guild, id=2, name="RoleB"))  # type: ignore[arg-type]

    asyncio.run(run_events())
    assert [e.title for e in sent_embeds] == [
        "✏️ Сообщение отредактировано",
        "🗑️ Сообщение удалено",
        "🎭 Изменение ролей",
        "🗑️ Роль удалена",
    ]


def test_rules_message_created_only_if_missing_and_toggles_role() -> None:
    rules_embed = build_rules_notify_embed()
    assert rules_embed.title == RULES_EMBED_TITLE
    assert rules_embed.footer.text == "WayZer Rules • Уведомления"

    bot = GModStatusBot(
        _make_config(rules_channel_id=882699737604702228, rules_role_id=1350791739601846343)
    )
    bot._connection.user = SimpleNamespace(id=777)  # type: ignore[assignment]

    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()

    async def empty_history(limit: int = 50):
        if False:
            yield None

    channel.history = empty_history
    bot.get_channel = MagicMock(return_value=channel)

    asyncio.run(bot._ensure_rules_message())
    channel.send.assert_awaited_once()

    existing_msg = SimpleNamespace(
        author=SimpleNamespace(id=777),
        components=[SimpleNamespace(children=[SimpleNamespace(custom_id="gmod:rules_notify")])],
        embeds=[SimpleNamespace(title=RULES_EMBED_TITLE)],
    )

    async def existing_history(limit: int = 50):
        yield existing_msg

    channel.send.reset_mock()
    channel.history = existing_history
    asyncio.run(bot._ensure_rules_message())
    channel.send.assert_not_awaited()

    role = SimpleNamespace(id=1350791739601846343, mention="<@&1350791739601846343>")
    guild = MagicMock()
    guild.get_role = MagicMock(return_value=role)

    member = MagicMock(spec=discord.Member)
    member.id = 42
    member.roles = []
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()

    async def run_toggle():
        view = RulesNotifyView(bot)

        inter1 = MagicMock()
        inter1.guild = guild
        inter1.user = member
        inter1.response = MagicMock()
        inter1.response.send_message = AsyncMock()
        await view.toggle_rules_role.callback(inter1)
        member.add_roles.assert_awaited_once()
        assert "выдана" in inter1.response.send_message.await_args.args[0]
        assert inter1.response.send_message.await_args.kwargs["ephemeral"] is True

        member.roles = [role]
        inter2 = MagicMock()
        inter2.guild = guild
        inter2.user = member
        inter2.response = MagicMock()
        inter2.response.send_message = AsyncMock()
        await view.toggle_rules_role.callback(inter2)
        member.remove_roles.assert_awaited_once()
        assert "снята" in inter2.response.send_message.await_args.args[0]
        assert inter2.response.send_message.await_args.kwargs["ephemeral"] is True

    asyncio.run(run_toggle())


def test_vk_post_parsing_and_embed_and_state(tmp_path: Path) -> None:
    assert (
        normalize_vk_text("Привет [club139589297|WayZer] и [https://play.wayzer.ru/|сайт]")
        == "Привет [WayZer](https://vk.com/club139589297) и [сайт](https://play.wayzer.ru/)"
    )

    raw_item = {
        "id": 79365,
        "owner_id": -139589297,
        "date": 1796990441,
        "text": "🎁 500₽ КАЖДОМУ!",
        "attachments": [
            {
                "type": "photo",
                "photo": {
                    "sizes": [
                        {"width": 100, "height": 100, "url": "https://img.example/small.jpg"},
                        {"width": 1200, "height": 800, "url": "https://img.example/large.jpg"},
                    ]
                },
            }
        ],
    }
    post = parse_vk_post(raw_item)
    assert post.post_id == 79365
    assert post.url == "https://vk.com/wall-139589297_79365"
    assert post.image_url == "https://img.example/large.jpg"

    embed = build_vk_post_embed(post)
    assert embed.title == "✨ Новая публикация ВКонтакте"
    assert embed.url == "https://vk.com/wall-139589297_79365"
    assert embed.description == "🎁 500₽ КАЖДОМУ!"
    assert embed.image.url == "https://img.example/large.jpg"
    assert embed.footer.text == "WayZer Feed"

    state_file = tmp_path / "vk_state.json"
    assert load_last_vk_post_id(state_file) is None
    save_last_vk_post_id(state_file, 79365)
    assert load_last_vk_post_id(state_file) == 79365


def test_vk_feed_loop_seeds_first_run_then_posts_new(tmp_path: Path) -> None:
    state_file = tmp_path / "vk_state.json"
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()

    p_old = VkPost(post_id=100, owner_id=-1, date=1700000000, text="Old", url="https://vk.com/wall-1_100")
    p_new = VkPost(post_id=101, owner_id=-1, date=1700000100, text="New!", url="https://vk.com/wall-1_101")

    with patch("bot.VK_STATE_FILE", state_file):
        bot = GModStatusBot(
            _make_config(vk_token="tok", vk_channel_id=883275946092793877, vk_ping_everyone=True)
        )
        bot.get_channel = MagicMock(return_value=channel)

        with patch("bot.fetch_vk_posts", new=AsyncMock(return_value=[p_old])):
            asyncio.run(bot.vk_feed_loop.coro(bot))
        channel.send.assert_not_awaited()
        assert load_last_vk_post_id(state_file) == 100

        with patch("bot.fetch_vk_posts", new=AsyncMock(return_value=[p_new, p_old])):
            asyncio.run(bot.vk_feed_loop.coro(bot))
        channel.send.assert_awaited_once()
        kwargs = channel.send.await_args.kwargs
        assert kwargs["content"] == "@everyone"
        assert kwargs["allowed_mentions"].everyone is True
        assert kwargs["embed"].description == "New!"
        assert load_last_vk_post_id(state_file) == 101


def test_vk_feed_loop_seeds_zero_on_empty_group_then_posts_first(tmp_path: Path) -> None:
    state_file = tmp_path / "vk_state_empty.json"
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()

    p_first = VkPost(post_id=1, owner_id=-244322375, date=1700000200, text="First!", url="https://vk.com/wall-244322375_1")

    with patch("bot.VK_STATE_FILE", state_file):
        bot = GModStatusBot(
            _make_config(vk_token="tok", vk_channel_id=1583110708563021935, vk_ping_everyone=True)
        )
        bot.get_channel = MagicMock(return_value=channel)

        with patch("bot.fetch_vk_posts", new=AsyncMock(return_value=[])):
            asyncio.run(bot.vk_feed_loop.coro(bot))
        channel.send.assert_not_awaited()
        assert load_last_vk_post_id(state_file) == 0

        with patch("bot.fetch_vk_posts", new=AsyncMock(return_value=[p_first])):
            asyncio.run(bot.vk_feed_loop.coro(bot))
        channel.send.assert_awaited_once()
        assert load_last_vk_post_id(state_file) == 1


def test_promo_embed_and_command_execution() -> None:
    embed = build_promo_embed(
        code="malo",
        reward_type="рублей",
        amount=500,
        expires="суббота",
    )
    assert embed.title == "🎁 НОВЫЙ ПРОМОКОД"
    assert embed.description == "Скорее заходи на сервер и активируй свежий бонус!"
    assert embed.footer.text == "WayZer Promo • Приятной игры!"
    assert embed.image.url == "attachment://promo.jpg"
    fields = {f.name: f.value for f in embed.fields}
    assert fields["🎫 Награда"] == "**500** рублей"
    assert fields["🔑 Код"] == "`malo`"
    assert fields["📊 Лимит"] == "без ограничений"
    assert fields["⏳ Срок действия"] == "до суббота"
    assert "`darkrp.wayzer.ru`" in fields["🔗 Подключение"]
    assert "https://vk.cc/ap7VYk" in fields["🔗 Подключение"]

    bot = GModStatusBot(_make_config(promo_allowed_user_ids=(204908521240657920, 1024133665506218024)))
    promo_cmd = bot.tree.get_command("promo")
    assert promo_cmd is not None

    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 883275946092793877
    channel.send = AsyncMock()

    unauthorized = MagicMock(spec=discord.Member)
    unauthorized.id = 999999
    unauthorized.guild_permissions = SimpleNamespace(manage_guild=True, administrator=True)
    inter_denied = MagicMock()
    inter_denied.user = unauthorized
    inter_denied.channel = channel
    inter_denied.response = MagicMock()
    inter_denied.response.send_message = AsyncMock()

    asyncio.run(
        promo_cmd.callback(
            inter_denied,
            "macan3",
            discord.app_commands.Choice(name="Кейсы", value="кейсов"),
            3,
            "до среды",
        )
    )
    inter_denied.response.send_message.assert_awaited_once()
    assert "нет доступа" in inter_denied.response.send_message.await_args.args[0]
    channel.send.assert_not_awaited()

    admin = MagicMock(spec=discord.Member)
    admin.id = 1024133665506218024
    admin.guild_permissions = SimpleNamespace(manage_guild=True, administrator=False)

    interaction = MagicMock()
    interaction.user = admin
    interaction.channel = channel
    interaction.response = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()

    asyncio.run(
        promo_cmd.callback(
            interaction,
            "macan3",
            discord.app_commands.Choice(name="Кейсы", value="кейсов"),
            3,
            "до среды",
        )
    )
    channel.send.assert_awaited_once()
    send_kwargs = channel.send.await_args.kwargs
    assert send_kwargs["content"] == "@everyone"
    assert send_kwargs["allowed_mentions"].everyone is True
    assert send_kwargs["embed"].fields[0].value == "**3** кейсов"
    assert send_kwargs["embed"].fields[1].value == "`macan3`"
    assert send_kwargs["embed"].fields[3].value == "до среды"
    interaction.followup.send.assert_awaited_once()


def test_commands_channel_restriction() -> None:
    bot = GModStatusBot(
        _make_config(guild_id=275515018282532865, commands_channel_id=885846042711564288)
    )
    bot.query_server = AsyncMock(  # type: ignore[method-assign]
        return_value=ServerStatus(
            online=True,
            address="46.174.54.203:27015",
            server_name="Test",
            player_count=5,
            max_players=128,
        )
    )
    online_cmd = bot.tree.get_command("online")
    assert online_cmd is not None

    async def run():
        wrong_ch = MagicMock()
        wrong_ch.guild_id = 275515018282532865
        wrong_ch.channel_id = 921449980072456232
        wrong_ch.response = MagicMock()
        wrong_ch.response.send_message = AsyncMock()
        wrong_ch.response.defer = AsyncMock()
        await online_cmd.callback(wrong_ch)
        wrong_ch.response.defer.assert_not_awaited()
        wrong_ch.response.send_message.assert_awaited_once()
        assert "<#885846042711564288>" in wrong_ch.response.send_message.await_args.args[0]
        assert wrong_ch.response.send_message.await_args.kwargs["ephemeral"] is True

        right_ch = MagicMock()
        right_ch.guild_id = 275515018282532865
        right_ch.channel_id = 885846042711564288
        right_ch.response = MagicMock()
        right_ch.response.defer = AsyncMock()
        right_ch.followup = MagicMock()
        right_ch.followup.send = AsyncMock()
        await online_cmd.callback(right_ch)
        right_ch.response.defer.assert_awaited_once()
        right_ch.followup.send.assert_awaited_once()

        other_guild = MagicMock()
        other_guild.guild_id = 1024135387238629496
        other_guild.channel_id = 1583110708563021935
        other_guild.response = MagicMock()
        other_guild.response.defer = AsyncMock()
        other_guild.followup = MagicMock()
        other_guild.followup.send = AsyncMock()
        await online_cmd.callback(other_guild)
        other_guild.response.defer.assert_awaited_once()
        other_guild.followup.send.assert_awaited_once()

    asyncio.run(run())


def test_moderation_audit_embeds_and_listeners() -> None:
    mod = SimpleNamespace(id=50, mention="<@50>")
    user = SimpleNamespace(
        id=42,
        bot=False,
        display_name="Violator",
        mention="<@42>",
        display_avatar=SimpleNamespace(url="https://example.com/v.png"),
    )
    until = datetime.now(UTC) + timedelta(minutes=10)

    to_embed = build_member_timeout_embed(
        user,  # type: ignore[arg-type]
        timed_out_until=until,
        moderator=mod,  # type: ignore[arg-type]
        reason="Флуд",
    )
    assert to_embed.title == "⏳ Выдан таймаут"
    to_fields = {f.name: f.value for f in to_embed.fields}
    assert to_fields["Выдал"] == "<@50>"
    assert to_fields["Причина"] == "Флуд"
    assert f"<t:{int(until.timestamp())}:f>" in to_fields["До"]

    unto_embed = build_member_timeout_embed(
        user,  # type: ignore[arg-type]
        timed_out_until=None,
        moderator=mod,  # type: ignore[arg-type]
    )
    assert unto_embed.title == "🔊 Таймаут снят"
    assert {f.name: f.value for f in unto_embed.fields}["Снял"] == "<@50>"

    kick_embed = build_member_kick_embed(user, moderator=mod, reason="Нарушение")  # type: ignore[arg-type]
    assert kick_embed.title == "👢 Кик с сервера"
    assert {f.name: f.value for f in kick_embed.fields}["Кикнул"] == "<@50>"

    ban_embed = build_member_ban_embed(user, moderator=mod, reason="Читы")  # type: ignore[arg-type]
    assert ban_embed.title == "🔨 Бан на сервере"
    assert {f.name: f.value for f in ban_embed.fields}["Забанил"] == "<@50>"

    bot = GModStatusBot(_make_config(log_channel_id=1295805998333952050, guild_id=1))
    sent_embeds: list[discord.Embed] = []

    async def fake_send(guild, embed):
        sent_embeds.append(embed)

    bot._send_log_embed = fake_send  # type: ignore[method-assign]
    guild = SimpleNamespace(id=1)

    async def run_mod_events():
        bot._find_audit_entry = AsyncMock(return_value=(mod, "Спам"))  # type: ignore[method-assign]
        m_before = SimpleNamespace(
            guild=guild, id=42, display_name="Violator", mention="<@42>",
            display_avatar=SimpleNamespace(url="https://example.com/v.png"),
            roles=[], timed_out_until=None,
        )
        m_after = SimpleNamespace(
            guild=guild, id=42, display_name="Violator", mention="<@42>",
            display_avatar=SimpleNamespace(url="https://example.com/v.png"),
            roles=[], timed_out_until=until,
        )
        await bot.on_member_update(m_before, m_after)  # type: ignore[arg-type]
        await bot.on_member_update(m_after, m_before)  # type: ignore[arg-type]

        # Normal leave (no kick/ban audit entry) logs member leave
        bot._find_audit_entry = AsyncMock(return_value=None)  # type: ignore[method-assign]
        await bot.on_member_remove(m_before)  # type: ignore[arg-type]

        # Actual kick (kick audit entry found)
        bot._find_audit_entry = AsyncMock(return_value=(mod, "Оскорбления"))  # type: ignore[method-assign]
        await bot.on_member_remove(m_before)  # type: ignore[arg-type]

        # Ban followed by on_member_remove must NOT double-log a leave
        bot._find_audit_entry = AsyncMock(return_value=(mod, "Читы"))  # type: ignore[method-assign]
        await bot.on_member_ban(guild, user)  # type: ignore[arg-type]
        bot._find_audit_entry = AsyncMock(return_value=None)  # type: ignore[method-assign]
        await bot.on_member_remove(m_before)  # type: ignore[arg-type]

        # Unban
        bot._find_audit_entry = AsyncMock(return_value=(mod, "Амнистия"))  # type: ignore[method-assign]
        await bot.on_member_unban(guild, user)  # type: ignore[arg-type]

    asyncio.run(run_mod_events())
    assert [e.title for e in sent_embeds] == [
        "⏳ Выдан таймаут",
        "🔊 Таймаут снят",
        "📤 Участник покинул сервер",
        "👢 Кик с сервера",
        "🔨 Бан на сервере",
        "🔓 Разбан на сервере",
    ]


def test_extended_audit_logs_nick_join_leave_bulk_role_create() -> None:
    now = datetime.now(UTC)
    guild = SimpleNamespace(id=1, member_count=420)
    member = SimpleNamespace(
        id=42,
        bot=False,
        guild=guild,
        display_name="Player",
        mention="<@42>",
        display_avatar=SimpleNamespace(url="https://example.com/p.png"),
        created_at=now - timedelta(days=30),
        joined_at=now - timedelta(days=5),
        roles=[
            SimpleNamespace(id=1, name="@everyone", mention="@everyone"),
            SimpleNamespace(id=2, name="VIP", mention="<@&2>"),
        ],
    )
    mod = SimpleNamespace(id=99, mention="<@99>")

    join_e = build_member_join_embed(member)  # type: ignore[arg-type]
    assert join_e.title == "📥 Участник присоединился"
    assert {f.name: f.value for f in join_e.fields}["На сервере"] == "420"

    leave_e = build_member_leave_embed(member)  # type: ignore[arg-type]
    assert leave_e.title == "📤 Участник покинул сервер"
    assert {f.name: f.value for f in leave_e.fields}["Роли"] == "<@&2>"

    self_nick_e = build_member_nick_embed(
        member,  # type: ignore[arg-type]
        before_nick=None,
        after_nick="NewNick",
        moderator=member,  # type: ignore[arg-type]
    )
    assert self_nick_e.title == "🏷️ Изменение никнейма"
    nick_fields = {f.name: f.value for f in self_nick_e.fields}
    assert nick_fields["Изменил"] == "Сам участник"
    assert nick_fields["Было"] == "*Не установлен*"
    assert nick_fields["Стало"] == "NewNick"

    unban_e = build_member_unban_embed(member, moderator=mod, reason="Апелляция")  # type: ignore[arg-type]
    assert unban_e.title == "🔓 Разбан на сервере"
    assert {f.name: f.value for f in unban_e.fields}["Разбанил"] == "<@99>"

    role_e = build_role_create_embed(
        SimpleNamespace(id=7, mention="<@&7>"),  # type: ignore[arg-type]
        creator=mod,  # type: ignore[arg-type]
    )
    assert role_e.title == "✨ Роль создана"

    ch = MagicMock(spec=discord.TextChannel)
    ch.mention = "<#55>"
    msgs = [
        SimpleNamespace(id=1, guild=guild, channel=ch, author=member, content="раз", attachments=[], stickers=[]),
        SimpleNamespace(id=2, guild=guild, channel=ch, author=member, content="два", attachments=[], stickers=[]),
    ]
    bulk_e = build_bulk_message_delete_embed(msgs, ch)  # type: ignore[arg-type]
    assert bulk_e.title == "🧹 Массовое удаление сообщений"
    bulk_fields = {f.name: f.value for f in bulk_e.fields}
    assert "2" in bulk_fields["Удалено"]
    assert "**Player**: раз" in bulk_fields["Последние сообщения"]

    bot = GModStatusBot(_make_config(log_channel_id=1295805998333952050, guild_id=1))
    sent_embeds: list[discord.Embed] = []

    async def fake_send(g, embed):
        sent_embeds.append(embed)

    bot._send_log_embed = fake_send  # type: ignore[method-assign]
    bot._find_audit_entry = AsyncMock(return_value=(mod, None))  # type: ignore[method-assign]
    bot._find_audit_actor = AsyncMock(return_value=mod)  # type: ignore[method-assign]

    async def run_listeners():
        await bot.on_member_join(member)  # type: ignore[arg-type]
        await bot.on_bulk_message_delete(msgs)  # type: ignore[arg-type]
        await bot.on_guild_role_create(SimpleNamespace(guild=guild, id=7, mention="<@&7>"))  # type: ignore[arg-type]
        m_b = SimpleNamespace(
            guild=guild, id=42, display_name="Player", mention="<@42>",
            display_avatar=SimpleNamespace(url="https://example.com/p.png"),
            roles=[], nick="Old", timed_out_until=None,
        )
        m_a = SimpleNamespace(
            guild=guild, id=42, display_name="Player", mention="<@42>",
            display_avatar=SimpleNamespace(url="https://example.com/p.png"),
            roles=[], nick="New", timed_out_until=None,
        )
        await bot.on_member_update(m_b, m_a)  # type: ignore[arg-type]

    asyncio.run(run_listeners())
    assert [e.title for e in sent_embeds] == [
        "📥 Участник присоединился",
        "🧹 Массовое удаление сообщений",
        "✨ Роль создана",
        "🏷️ Изменение никнейма",
    ]


def test_stats_store_and_chart_and_embed(tmp_path: Path) -> None:
    from PIL import Image

    from bot import StatsPeriodView
    from embeds import STATS_CHART_ATTACHMENT_URL, build_stats_embed
    from stats_chart import render_online_chart
    from stats_store import get_stats_summary, record_sample

    db_path = tmp_path / "stats.db"
    now_ts = 1_750_000_000

    empty_summary = get_stats_summary(db_path, period_hours=24, now_ts=now_ts)
    assert empty_summary.sample_count == 0
    assert empty_summary.points == ()
    assert empty_summary.record_ts is None

    empty_buf = render_online_chart(empty_summary)
    with Image.open(empty_buf) as img:
        assert img.format == "PNG"
        assert img.size == (920, 420)

    samples = [
        (now_ts - 3600 * 3, True, 12),
        (now_ts - 3600 * 2, True, 44),
        (now_ts - 3600 * 1, False, 0),
        (now_ts - 300, True, 28),
    ]
    for ts, online, count in samples:
        record_sample(
            db_path,
            ServerStatus(
                online=online,
                address="46.174.54.203:27015",
                server_name="WayZer's Role Play",
                player_count=count,
                max_players=128,
                map_name="rp_bangclaw",
            ),
            ts=ts,
        )

    summary = get_stats_summary(db_path, period_hours=24, now_ts=now_ts)
    assert summary.sample_count == 4
    assert summary.peak_players == 44
    assert summary.avg_players == 28  # round((12 + 44 + 28) / 3) over online samples
    assert summary.uptime_pct == 75.0
    assert summary.record_players == 44
    assert summary.record_ts == now_ts - 3600 * 2

    chart_buf = render_online_chart(summary)
    with Image.open(chart_buf) as img:
        assert img.format == "PNG"
        assert img.size == (920, 420)

    current_status = ServerStatus(
        online=True,
        address="46.174.54.203:27015",
        server_name="WayZer's Role Play",
        player_count=28,
        max_players=128,
        map_name="rp_bangclaw",
    )
    embed = build_stats_embed(current_status, summary, icon_url=None)
    assert "Статистика онлайна" in (embed.title or "")
    assert len(embed.fields) == 6
    assert embed.fields[0].value == "**28 / 128**"
    assert embed.fields[1].value == "**44** игроков"
    assert embed.image.url == STATS_CHART_ATTACHMENT_URL
    assert embed.footer.text == "WayZer Stats • Период: 24 часа"

    async def check_view() -> None:
        bot = GModStatusBot(_make_config())
        view = StatsPeriodView(bot, active_hours=168)
        buttons = [c for c in view.children if isinstance(c, discord.ui.Button)]
        assert [b.custom_id for b in buttons] == [
            "gmod:stats:24",
            "gmod:stats:168",
            "gmod:stats:720",
        ]
        assert buttons[1].style == discord.ButtonStyle.primary
        assert buttons[0].style == discord.ButtonStyle.secondary

        # Clicking on public message opens an ephemeral response instead of editing it
        bot.build_stats_payload = AsyncMock(return_value=(embed, []))  # type: ignore[method-assign]
        public_interaction = MagicMock()
        public_interaction.user = SimpleNamespace(id=101)
        public_interaction.message = SimpleNamespace(flags=SimpleNamespace(ephemeral=False))
        public_interaction.response = MagicMock()
        public_interaction.response.defer = AsyncMock()
        public_interaction.response.send_message = AsyncMock()
        public_interaction.followup = MagicMock()
        public_interaction.followup.send = AsyncMock()
        await view._handle_period(public_interaction, 168)
        public_interaction.response.defer.assert_awaited_once_with(ephemeral=True)
        public_interaction.followup.send.assert_awaited_once()
        assert public_interaction.followup.send.await_args.kwargs["ephemeral"] is True

        # Immediate second click by the same user hits cooldown
        public_interaction.response.defer.reset_mock()
        await view._handle_period(public_interaction, 720)
        public_interaction.response.defer.assert_not_awaited()
        public_interaction.response.send_message.assert_awaited_once()
        assert "Подождите" in public_interaction.response.send_message.await_args.args[0]

        # Clicking inside the ephemeral response by another user edits that ephemeral response
        ephemeral_interaction = MagicMock()
        ephemeral_interaction.user = SimpleNamespace(id=202)
        ephemeral_interaction.message = SimpleNamespace(flags=SimpleNamespace(ephemeral=True))
        ephemeral_interaction.response = MagicMock()
        ephemeral_interaction.response.defer = AsyncMock()
        ephemeral_interaction.edit_original_response = AsyncMock()
        await view._handle_period(ephemeral_interaction, 720)
        ephemeral_interaction.response.defer.assert_awaited_once_with()
        ephemeral_interaction.edit_original_response.assert_awaited_once()

    asyncio.run(check_view())


def test_staff_role_sync_add_remove_and_member_leave() -> None:
    from role_sync import (
        STAFF_ROLE_MAPPING,
        STAFF_SYNC_SOURCE_GUILD_ID,
        STAFF_SYNC_TARGET_GUILD_ID,
        compute_target_role_diff,
    )

    # Pure diff calculation
    add_ids, remove_ids = compute_target_role_diff(
        {435257064290516992, 1280141486905888779},  # Helper + Forum
        {882627871078776852, 999999},               # Moder (stale) + unrelated role
    )
    assert add_ids == [882627512750981150, 935495335541882910]
    assert remove_ids == [882627871078776852]

    bot = GModStatusBot(_make_config(guild_id=STAFF_SYNC_TARGET_GUILD_ID))

    target_roles = {
        target_id: SimpleNamespace(id=target_id, name=f"role_{target_id}")
        for target_id in STAFF_ROLE_MAPPING.values()
    }
    unrelated_role = SimpleNamespace(id=111111, name="Player")

    target_member = MagicMock()
    target_member.id = 777
    target_member.bot = False
    target_member.roles = [unrelated_role, target_roles[882627871078776852]]
    target_member.add_roles = AsyncMock()
    target_member.remove_roles = AsyncMock()

    target_guild = MagicMock(spec=discord.Guild)
    target_guild.id = STAFF_SYNC_TARGET_GUILD_ID
    target_guild.get_member = MagicMock(return_value=target_member)
    target_guild.get_role = MagicMock(side_effect=lambda rid: target_roles.get(rid))

    source_guild = MagicMock(spec=discord.Guild)
    source_guild.id = STAFF_SYNC_SOURCE_GUILD_ID

    bot.get_guild = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda gid: (
            target_guild
            if gid == STAFF_SYNC_TARGET_GUILD_ID
            else (source_guild if gid == STAFF_SYNC_SOURCE_GUILD_ID else None)
        )
    )

    async def run_sync() -> None:
        # 1. Admin role added & Moder removed on source guild
        src_before = SimpleNamespace(
            id=777,
            bot=False,
            guild=source_guild,
            roles=[SimpleNamespace(id=435256829522477076)],
        )
        src_after = SimpleNamespace(
            id=777,
            bot=False,
            guild=source_guild,
            roles=[SimpleNamespace(id=435256571845410818)],
        )
        await bot.on_member_update(src_before, src_after)  # type: ignore[arg-type]

        target_member.add_roles.assert_awaited_once()
        assert target_member.add_roles.await_args.args == (target_roles[882627944063856750],)
        target_member.remove_roles.assert_awaited_once()
        assert target_member.remove_roles.await_args.args == (target_roles[882627871078776852],)

        # Simulate target_member now having Admin + unrelated role
        target_member.add_roles.reset_mock()
        target_member.remove_roles.reset_mock()
        target_member.roles = [unrelated_role, target_roles[882627944063856750]]

        # 2. Member kicked/leaves source guild -> all synced roles removed, unrelated kept
        await bot.on_member_remove(src_after)  # type: ignore[arg-type]
        target_member.add_roles.assert_not_awaited()
        target_member.remove_roles.assert_awaited_once()
        assert target_member.remove_roles.await_args.args == (target_roles[882627944063856750],)

    asyncio.run(run_sync())
