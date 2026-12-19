from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import logging
import math
import sys
import time
from logging.handlers import RotatingFileHandler

import discord
from discord import app_commands
from discord.ext import commands, tasks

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
)
from config import BASE_DIR, BotConfig, load_config
from embeds import (
    LOGO_ATTACHMENT_URL,
    PROMO_ATTACHMENT_URL,
    RULES_EMBED_TITLE,
    STATS_CHART_ATTACHMENT_URL,
    build_live_status_embed,
    build_players_embed,
    build_presence_text,
    build_promo_embed,
    build_rules_notify_embed,
    build_stats_embed,
    build_status_embed,
    build_vk_post_embed,
)
from gmod_query import ServerStatus, fetch_server_status
from role_sync import (
    MANAGED_SOURCE_ROLE_IDS,
    MANAGED_TARGET_ROLE_IDS,
    STAFF_SYNC_SOURCE_GUILD_ID,
    STAFF_SYNC_TARGET_GUILD_ID,
    compute_target_role_diff,
)
from stats_chart import render_online_chart
from stats_store import get_stats_summary, record_sample
from vk_feed import fetch_vk_posts, load_last_vk_post_id, save_last_vk_post_id


LOG_FILE = BASE_DIR / "bot.log"
LOGO_PATH = BASE_DIR / "assets" / "logo.png"
PROMO_IMAGE_PATH = BASE_DIR / "assets" / "promo.jpg"
VK_STATE_FILE = BASE_DIR / "vk_state.json"
STATS_DB_FILE = BASE_DIR / "stats.db"
STATS_SAMPLE_INTERVAL_SECONDS = 300.0
REFRESH_COOLDOWN_SECONDS = 10.0
STATS_COOLDOWN_SECONDS = 10.0
QUERY_CACHE_TTL_SECONDS = 10.0

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
    ],
)
logger = logging.getLogger("gmod_status_bot")


def _get_logo_file() -> tuple[discord.File | None, str | None]:
    if LOGO_PATH.exists():
        return discord.File(LOGO_PATH, filename="logo.png"), LOGO_ATTACHMENT_URL
    return None, None


def _get_promo_banner_file() -> tuple[discord.File | None, str | None]:
    if PROMO_IMAGE_PATH.exists():
        return discord.File(PROMO_IMAGE_PATH, filename="promo.jpg"), PROMO_ATTACHMENT_URL
    return None, None


class PlayersRefreshView(discord.ui.View):
    def __init__(self, bot: GModStatusBot) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self._cooldowns: dict[int, float] = {}

    def _prune_cooldowns(self, now: float) -> None:
        if len(self._cooldowns) <= 200:
            return
        expired = [k for k, ts in self._cooldowns.items() if (now - ts) >= REFRESH_COOLDOWN_SECONDS]
        for key in expired:
            del self._cooldowns[key]

    @discord.ui.button(
        label="Обновить список",
        style=discord.ButtonStyle.secondary,
        emoji="🔄",
        custom_id="gmod:refresh_players",
    )
    async def refresh_players(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        now = time.monotonic()
        cooldown_key = interaction.message.id if interaction.message else interaction.user.id
        last_refresh = self._cooldowns.get(cooldown_key)
        if last_refresh is not None and (now - last_refresh) < REFRESH_COOLDOWN_SECONDS:
            remaining = max(1, math.ceil(REFRESH_COOLDOWN_SECONDS - (now - last_refresh)))
            await interaction.response.send_message(
                f"⏳ Подождите {remaining} сек. перед следующим обновлением списка.",
                ephemeral=True,
            )
            return

        self._prune_cooldowns(now)
        self._cooldowns[cooldown_key] = now

        await interaction.response.defer()
        status = await self.bot.query_server(include_players=True)
        logo_file, icon_url = _get_logo_file()
        attachments = [logo_file] if logo_file else []
        await interaction.edit_original_response(
            embed=build_players_embed(status, icon_url=icon_url),
            attachments=attachments,
            view=self,
        )


class StatsPeriodView(discord.ui.View):
    """Persistent period switcher buttons for the `/stats` embed."""

    def __init__(self, bot: GModStatusBot, *, active_hours: int = 24) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self._apply_active_style(active_hours)

    def _apply_active_style(self, active_hours: int) -> None:
        mapping = {
            "gmod:stats:24": 24,
            "gmod:stats:168": 168,
            "gmod:stats:720": 720,
        }
        for child in self.children:
            if isinstance(child, discord.ui.Button) and child.custom_id in mapping:
                child.style = (
                    discord.ButtonStyle.primary
                    if mapping[child.custom_id] == active_hours
                    else discord.ButtonStyle.secondary
                )

    async def _handle_period(
        self, interaction: discord.Interaction, period_hours: int
    ) -> None:
        now = time.monotonic()
        user_id = interaction.user.id
        cooldowns = self.bot._stats_cooldowns
        last_used = cooldowns.get(user_id)
        if last_used is not None and (now - last_used) < STATS_COOLDOWN_SECONDS:
            remaining = max(1, math.ceil(STATS_COOLDOWN_SECONDS - (now - last_used)))
            await interaction.response.send_message(
                f"⏳ Подождите {remaining} сек. перед следующим переключением графика.",
                ephemeral=True,
            )
            return

        if len(cooldowns) > 200:
            expired = [k for k, ts in cooldowns.items() if (now - ts) >= STATS_COOLDOWN_SECONDS]
            for key in expired:
                del cooldowns[key]
        cooldowns[user_id] = now

        is_ephemeral = bool(interaction.message and interaction.message.flags.ephemeral)
        if is_ephemeral:
            await interaction.response.defer()
            embed, files = await self.bot.build_stats_payload(period_hours)
            view = StatsPeriodView(self.bot, active_hours=period_hours)
            await interaction.edit_original_response(
                embed=embed,
                attachments=files,
                view=view,
            )
            return

        await interaction.response.defer(ephemeral=True)
        embed, files = await self.bot.build_stats_payload(period_hours)
        view = StatsPeriodView(self.bot, active_hours=period_hours)
        await interaction.followup.send(
            embed=embed,
            files=files,
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(
        label="24 часа",
        style=discord.ButtonStyle.primary,
        custom_id="gmod:stats:24",
    )
    async def period_24h(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle_period(interaction, 24)

    @discord.ui.button(
        label="7 дней",
        style=discord.ButtonStyle.secondary,
        custom_id="gmod:stats:168",
    )
    async def period_7d(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle_period(interaction, 168)

    @discord.ui.button(
        label="30 дней",
        style=discord.ButtonStyle.secondary,
        custom_id="gmod:stats:720",
    )
    async def period_30d(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle_period(interaction, 720)


class RulesNotifyView(discord.ui.View):
    def __init__(self, bot: GModStatusBot) -> None:
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(
        label="Подписаться / Отписаться",
        style=discord.ButtonStyle.secondary,
        custom_id="gmod:rules_notify",
    )
    async def toggle_rules_role(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        role_id = self.bot.config.rules_role_id
        guild = interaction.guild
        member = interaction.user
        if role_id is None or guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "❌ Не удалось определить сервер или пользователя.",
                ephemeral=True,
            )
            return

        role = guild.get_role(role_id)
        if role is None:
            await interaction.response.send_message(
                "❌ Роль уведомлений не найдена на сервере.",
                ephemeral=True,
            )
            return

        try:
            if role in member.roles:
                await member.remove_roles(
                    role, reason="Отписка от уведомлений об изменениях правил"
                )
                await interaction.response.send_message(
                    f"🔕 Роль {role.mention} снята. Вы отписались от уведомлений о правилах.",
                    ephemeral=True,
                )
            else:
                await member.add_roles(
                    role, reason="Подписка на уведомления об изменениях правил"
                )
                await interaction.response.send_message(
                    f"🔔 Роль {role.mention} выдана. Вы подписались на уведомления о правилах.",
                    ephemeral=True,
                )
        except discord.Forbidden:
            logger.warning(
                "Нет прав для выдачи/снятия роли %s у пользователя %s", role_id, member.id
            )
            await interaction.response.send_message(
                "❌ У бота нет прав на управление этой ролью.",
                ephemeral=True,
            )
        except discord.DiscordException as exc:
            logger.warning("Ошибка переключения роли %s: %s", role_id, exc)
            await interaction.response.send_message(
                "❌ Не удалось обновить роль. Попробуйте позже.",
                ephemeral=True,
            )


class GModStatusBot(commands.Bot):
    def __init__(self, config: BotConfig) -> None:
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.config = config
        self._last_presence_text: str | None = None
        self._live_status_message_id: int | None = None
        self._players_query_lock = asyncio.Lock()
        self._players_cache: tuple[float, ServerStatus] | None = None
        self._voice_sessions: dict[tuple[int, int], float] = {}
        self._recent_bans: dict[tuple[int, int], float] = {}
        self._rules_message_checked = False
        self._staff_roles_synced = False
        self._vk_last_post_id: int | None = load_last_vk_post_id(VK_STATE_FILE)
        self._last_stats_sample_ts: float = 0.0
        self._stats_cooldowns: dict[int, float] = {}
        self._register_commands()

    async def build_stats_payload(
        self, period_hours: int = 24
    ) -> tuple[discord.Embed, list[discord.File]]:
        status = await self.query_server(include_players=False)
        now_ts = int(time.time())
        await asyncio.to_thread(record_sample, STATS_DB_FILE, status, ts=now_ts)
        summary = await asyncio.to_thread(
            get_stats_summary, STATS_DB_FILE, period_hours=period_hours, now_ts=now_ts
        )
        chart_buf = await asyncio.to_thread(
            render_online_chart, summary, logo_path=LOGO_PATH
        )
        chart_file = discord.File(chart_buf, filename="stats.png")
        logo_file, icon_url = _get_logo_file()
        files = [chart_file]
        if logo_file is not None:
            files.append(logo_file)
        embed = build_stats_embed(
            status,
            summary,
            chart_url=STATS_CHART_ATTACHMENT_URL,
            icon_url=icon_url,
        )
        return embed, files

    async def query_server(self, *, include_players: bool = False) -> ServerStatus:
        if not include_players:
            return await fetch_server_status(
                host=self.config.server_host,
                port=self.config.server_port,
                timeout=self.config.query_timeout,
                include_players=False,
            )

        now = time.monotonic()
        if self._players_cache is not None and (now - self._players_cache[0]) < QUERY_CACHE_TTL_SECONDS:
            return self._players_cache[1]

        async with self._players_query_lock:
            now = time.monotonic()
            if (
                self._players_cache is not None
                and (now - self._players_cache[0]) < QUERY_CACHE_TTL_SECONDS
            ):
                return self._players_cache[1]

            status = await fetch_server_status(
                host=self.config.server_host,
                port=self.config.server_port,
                timeout=self.config.query_timeout,
                include_players=True,
            )
            self._players_cache = (time.monotonic(), status)
            return status

    async def _ensure_commands_channel(self, interaction: discord.Interaction) -> bool:
        allowed_ch_id = self.config.commands_channel_id
        if not allowed_ch_id:
            return True
        if self.config.guild_id and interaction.guild_id != self.config.guild_id:
            return True
        if interaction.channel_id == allowed_ch_id:
            return True
        await interaction.response.send_message(
            f"❌ Используйте эту команду в канале <#{allowed_ch_id}>.",
            ephemeral=True,
        )
        return False

    def _register_commands(self) -> None:
        @self.tree.command(
            name="online",
            description="Показать текущий онлайн и топ-10 активных сессий Garry's Mod",
        )
        async def online_cmd(interaction: discord.Interaction) -> None:
            if not await self._ensure_commands_channel(interaction):
                return
            await interaction.response.defer()
            status = await self.query_server(include_players=True)
            logo_file, icon_url = _get_logo_file()
            embed = build_status_embed(status, icon_url=icon_url)
            if logo_file:
                await interaction.followup.send(embed=embed, file=logo_file)
            else:
                await interaction.followup.send(embed=embed)

        @self.tree.command(
            name="players",
            description="Показать список всех игроков на сервере Garry's Mod",
        )
        async def players_cmd(interaction: discord.Interaction) -> None:
            if not await self._ensure_commands_channel(interaction):
                return
            await interaction.response.defer()
            status = await self.query_server(include_players=True)
            logo_file, icon_url = _get_logo_file()
            embed = build_players_embed(status, icon_url=icon_url)
            if logo_file:
                await interaction.followup.send(
                    embed=embed,
                    file=logo_file,
                    view=PlayersRefreshView(self),
                )
            else:
                await interaction.followup.send(
                    embed=embed,
                    view=PlayersRefreshView(self),
                )

        @self.tree.command(
            name="promo",
            description="Опубликовать карточку нового промокода в текущем канале",
        )
        @app_commands.default_permissions(manage_guild=True)
        @app_commands.rename(
            code="код",
            reward_type="тип",
            amount="количество",
            expires="дата",
            limit="лимит",
            ping_everyone="пинг",
        )
        @app_commands.describe(
            code="Промокод (например: malo)",
            reward_type="Тип награды (рубли или кейсы)",
            amount="Количество рублей или кейсов",
            expires="Срок действия (например: до субботы или до 25.12)",
            limit="Лимит активаций (по умолчанию: без ограничений)",
            ping_everyone="Отправить @everyone над карточкой (по умолчанию: да)",
        )
        @app_commands.choices(
            reward_type=[
                app_commands.Choice(name="Рубли", value="рублей"),
                app_commands.Choice(name="Кейсы", value="кейсов"),
            ]
        )
        async def promo_cmd(
            interaction: discord.Interaction,
            code: str,
            reward_type: app_commands.Choice[str],
            amount: app_commands.Range[int, 1, 1_000_000],
            expires: str,
            limit: str = "без ограничений",
            ping_everyone: bool = True,
        ) -> None:
            member = interaction.user
            allowed_ids = self.config.promo_allowed_user_ids
            if allowed_ids:
                if member.id not in allowed_ids:
                    await interaction.response.send_message(
                        "❌ У вас нет доступа к команде `/promo`.",
                        ephemeral=True,
                    )
                    return
            elif isinstance(member, discord.Member) and not (
                member.guild_permissions.manage_guild or member.guild_permissions.administrator
            ):
                await interaction.response.send_message(
                    "❌ У вас нет прав для публикации промокодов.",
                    ephemeral=True,
                )
                return

            channel = interaction.channel
            if not isinstance(channel, discord.TextChannel):
                await interaction.response.send_message(
                    "❌ Команду можно использовать только в текстовом канале.",
                    ephemeral=True,
                )
                return

            await interaction.response.defer(ephemeral=True)
            logo_file, icon_url = _get_logo_file()
            banner_file, banner_url = _get_promo_banner_file()
            embed = build_promo_embed(
                code=code,
                reward_type=reward_type.value,
                amount=amount,
                expires=expires,
                limit=limit,
                icon_url=icon_url,
                banner_url=banner_url,
            )
            files = [f for f in (banner_file, logo_file) if f is not None]
            content = "@everyone" if ping_everyone else None
            allowed_mentions = discord.AllowedMentions(everyone=ping_everyone)

            try:
                await channel.send(
                    content=content,
                    embed=embed,
                    files=files,
                    allowed_mentions=allowed_mentions,
                )
                await interaction.followup.send("✅ Промокод опубликован.", ephemeral=True)
            except discord.DiscordException as exc:
                logger.warning("Ошибка публикации промокода в канал %s: %s", channel.id, exc)
                await interaction.followup.send(
                    f"❌ Не удалось опубликовать промокод: {exc}",
                    ephemeral=True,
                )

    async def setup_hook(self) -> None:
        self.add_view(PlayersRefreshView(self))
        self.add_view(RulesNotifyView(self))
        if self.config.enable_stats:
            self.add_view(StatsPeriodView(self))

        target_guild_ids = list(
            dict.fromkeys(
                ([self.config.guild_id] if self.config.guild_id else [])
                + list(self.config.extra_guild_ids)
            )
        )
        if target_guild_ids:
            for gid in target_guild_ids:
                guild = discord.Object(id=gid)
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                logger.info("Синхронизировано %d slash-команд для guild=%s", len(synced), gid)
            if self.application_id is not None:
                stale_global = await self.tree.fetch_commands()
                if stale_global:
                    await self.http.bulk_upsert_global_commands(self.application_id, [])
                    logger.info(
                        "Удалено %d устаревших глобальных slash-команд", len(stale_global)
                    )
        else:
            synced = await self.tree.sync()
            logger.info("Синхронизировано %d глобальных slash-команд", len(synced))

        self.status_update_loop.change_interval(seconds=self.config.update_interval)
        self.status_update_loop.start()

        if self.config.live_status_channel_id:
            self.live_status_loop.change_interval(seconds=self.config.live_status_interval)
            self.live_status_loop.start()

        if self.config.vk_token and self.config.vk_channel_id:
            self.vk_feed_loop.change_interval(seconds=self.config.vk_poll_interval)
            self.vk_feed_loop.start()

    async def on_ready(self) -> None:
        now = time.monotonic()
        for guild in self.guilds:
            if self.config.guild_id and guild.id != self.config.guild_id:
                continue
            for vc in guild.voice_channels:
                for member in vc.members:
                    self._voice_sessions.setdefault((guild.id, member.id), now)
        logger.info(
            "Бот запущен как %s (id=%s). Отслеживаемый сервер: %s",
            self.user,
            self.user.id if self.user else "?",
            self.config.server_address,
        )
        if not self._rules_message_checked:
            self._rules_message_checked = True
            await self._ensure_rules_message()
        if not self._staff_roles_synced:
            self._staff_roles_synced = True
            await self._reconcile_all_staff_roles()

    async def _get_or_fetch_member(
        self, guild: discord.Guild, user_id: int
    ) -> discord.Member | None:
        member = guild.get_member(user_id)
        if member is not None:
            return member
        try:
            return await guild.fetch_member(user_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return None

    async def _sync_staff_roles_for_user(
        self,
        user_id: int,
        *,
        source_role_ids: set[int] | frozenset[int] | None = None,
    ) -> None:
        target_guild = self.get_guild(STAFF_SYNC_TARGET_GUILD_ID)
        if target_guild is None:
            return

        target_member = await self._get_or_fetch_member(target_guild, user_id)
        if target_member is None or target_member.bot:
            return

        if source_role_ids is None:
            source_guild = self.get_guild(STAFF_SYNC_SOURCE_GUILD_ID)
            if source_guild is None:
                return
            source_member = await self._get_or_fetch_member(source_guild, user_id)
            if source_member is None:
                source_role_ids = frozenset()
            else:
                source_role_ids = {r.id for r in source_member.roles}

        current_target_ids = {r.id for r in target_member.roles}
        add_ids, remove_ids = compute_target_role_diff(source_role_ids, current_target_ids)
        if not add_ids and not remove_ids:
            return

        roles_to_add = [r for rid in add_ids if (r := target_guild.get_role(rid)) is not None]
        roles_to_remove = [
            r for rid in remove_ids if (r := target_guild.get_role(rid)) is not None
        ]
        reason = f"Синхронизация ролей с сервером администрации ({STAFF_SYNC_SOURCE_GUILD_ID})"

        try:
            if roles_to_add:
                await target_member.add_roles(*roles_to_add, reason=reason)
                logger.info(
                    "Синхронизация ролей: выданы %s пользователю %s (%s)",
                    [r.name for r in roles_to_add],
                    target_member,
                    target_member.id,
                )
            if roles_to_remove:
                await target_member.remove_roles(*roles_to_remove, reason=reason)
                logger.info(
                    "Синхронизация ролей: сняты %s у пользователя %s (%s)",
                    [r.name for r in roles_to_remove],
                    target_member,
                    target_member.id,
                )
        except (discord.Forbidden, discord.HTTPException) as exc:
            logger.warning(
                "Не удалось синхронизировать роли пользователю %s (%s): %s",
                target_member,
                target_member.id,
                exc,
            )

    async def _reconcile_all_staff_roles(self) -> None:
        source_guild = self.get_guild(STAFF_SYNC_SOURCE_GUILD_ID)
        target_guild = self.get_guild(STAFF_SYNC_TARGET_GUILD_ID)
        if source_guild is None or target_guild is None:
            return

        checked_ids: set[int] = set()
        for member in list(source_guild.members):
            if member.bot:
                continue
            checked_ids.add(member.id)
            await self._sync_staff_roles_for_user(
                member.id,
                source_role_ids={r.id for r in member.roles},
            )

        for member in list(target_guild.members):
            if member.bot or member.id in checked_ids:
                continue
            if any(r.id in MANAGED_TARGET_ROLE_IDS for r in member.roles):
                await self._sync_staff_roles_for_user(member.id, source_role_ids=frozenset())

    async def _ensure_rules_message(self) -> None:
        channel_id = self.config.rules_channel_id
        role_id = self.config.rules_role_id
        if not channel_id or not role_id:
            return

        channel = self.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(channel_id)
            except discord.DiscordException as exc:
                logger.warning("Не удалось получить канал правил %s: %s", channel_id, exc)
                return

        if not isinstance(channel, discord.TextChannel):
            logger.warning("Канал правил %s не является текстовым каналом.", channel_id)
            return

        try:
            async for msg in channel.history(limit=50):
                if self.user and msg.author.id == self.user.id:
                    has_button = any(
                        getattr(child, "custom_id", None) == "gmod:rules_notify"
                        for row in msg.components
                        for child in getattr(row, "children", ())
                    )
                    has_title = any(embed.title == RULES_EMBED_TITLE for embed in msg.embeds)
                    if has_button or has_title:
                        return

            logo_file, icon_url = _get_logo_file()
            embed = build_rules_notify_embed(icon_url=icon_url)
            view = RulesNotifyView(self)
            if logo_file:
                await channel.send(embed=embed, file=logo_file, view=view)
            else:
                await channel.send(embed=embed, view=view)
            logger.info("Отправлено сообщение уведомлений о правилах в канал %s", channel_id)
        except discord.DiscordException as exc:
            logger.warning(
                "Не удалось проверить/отправить сообщение о правилах в канал %s: %s",
                channel_id,
                exc,
            )

    def _is_tracked_guild(self, guild: discord.Guild | None) -> bool:
        if guild is None or self.config.log_channel_id is None:
            return False
        if self.config.guild_id and guild.id != self.config.guild_id:
            return False
        return True

    async def _send_log_embed(self, guild: discord.Guild | None, embed: discord.Embed) -> None:
        if not self._is_tracked_guild(guild) or self.config.log_channel_id is None:
            return
        channel_id = self.config.log_channel_id
        channel = self.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(channel_id)
            except discord.DiscordException as exc:
                logger.warning("Не удалось получить канал логов %s: %s", channel_id, exc)
                return

        if not isinstance(channel, discord.TextChannel):
            logger.warning("Канал логов %s не является текстовым каналом.", channel_id)
            return

        try:
            await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        except discord.DiscordException as exc:
            logger.warning("Не удалось отправить лог в канал %s: %s", channel_id, exc)

    async def _find_audit_entry(
        self,
        guild: discord.Guild,
        action: discord.AuditLogAction,
        *,
        target_id: int,
        channel_id: int | None = None,
        max_age_seconds: float = 10.0,
    ) -> tuple[discord.abc.User | None, str | None] | None:
        await asyncio.sleep(0.35)
        now = datetime.now(UTC)
        try:
            async for entry in guild.audit_logs(limit=5, action=action):
                if (now - entry.created_at).total_seconds() > max_age_seconds:
                    break
                entry_target = getattr(entry, "target", None)
                if entry_target is None or getattr(entry_target, "id", None) != target_id:
                    continue
                if channel_id is not None:
                    extra_ch = getattr(getattr(entry, "extra", None), "channel", None)
                    if getattr(extra_ch, "id", None) != channel_id:
                        continue
                return entry.user, getattr(entry, "reason", None)
        except discord.Forbidden:
            return None
        except discord.DiscordException as exc:
            logger.debug("Ошибка чтения журнала аудита (%s): %s", action, exc)
        return None

    async def _find_audit_actor(
        self,
        guild: discord.Guild,
        action: discord.AuditLogAction,
        *,
        target_id: int,
        channel_id: int | None = None,
        max_age_seconds: float = 10.0,
    ) -> discord.abc.User | None:
        entry = await self._find_audit_entry(
            guild,
            action,
            target_id=target_id,
            channel_id=channel_id,
            max_age_seconds=max_age_seconds,
        )
        return entry[0] if entry is not None else None

    async def on_message_delete(self, message: discord.Message) -> None:
        if message.author.bot or not self._is_tracked_guild(message.guild):
            return
        assert message.guild is not None
        deleter = await self._find_audit_actor(
            message.guild,
            discord.AuditLogAction.message_delete,
            target_id=message.author.id,
            channel_id=message.channel.id,
        )
        embed = build_message_delete_embed(message, deleter=deleter)
        await self._send_log_embed(message.guild, embed)

    async def on_bulk_message_delete(self, messages: list[discord.Message]) -> None:
        if not messages:
            return
        first = messages[0]
        if not self._is_tracked_guild(first.guild):
            return
        if not isinstance(first.channel, discord.abc.GuildChannel):
            return
        embed = build_bulk_message_delete_embed(messages, first.channel)
        await self._send_log_embed(first.guild, embed)

    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.author.bot or not self._is_tracked_guild(after.guild):
            return
        if before.content == after.content:
            return
        embed = build_message_edit_embed(before, after)
        await self._send_log_embed(after.guild, embed)

    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        if (
            after.guild.id == STAFF_SYNC_SOURCE_GUILD_ID
            and not getattr(after, "bot", False)
            and before.roles != after.roles
        ):
            before_ids = {r.id for r in before.roles}
            after_ids = {r.id for r in after.roles}
            if (before_ids ^ after_ids) & MANAGED_SOURCE_ROLE_IDS:
                await self._sync_staff_roles_for_user(after.id, source_role_ids=after_ids)

        if not self._is_tracked_guild(after.guild):
            return

        if before.roles != after.roles:
            before_ids = {r.id for r in before.roles}
            after_ids = {r.id for r in after.roles}
            added_roles = [r for r in after.roles if r.id not in before_ids]
            removed_roles = [r for r in before.roles if r.id not in after_ids]
            if added_roles or removed_roles:
                moderator = await self._find_audit_actor(
                    after.guild,
                    discord.AuditLogAction.member_role_update,
                    target_id=after.id,
                )
                embed = build_member_roles_embed(
                    after,
                    added_roles=added_roles,
                    removed_roles=removed_roles,
                    moderator=moderator,
                )
                await self._send_log_embed(after.guild, embed)

        before_nick = getattr(before, "nick", None)
        after_nick = getattr(after, "nick", None)
        if before_nick != after_nick:
            audit_nick = await self._find_audit_entry(
                after.guild,
                discord.AuditLogAction.member_update,
                target_id=after.id,
            )
            moderator = audit_nick[0] if audit_nick is not None else None
            embed = build_member_nick_embed(
                after,
                before_nick=before_nick,
                after_nick=after_nick,
                moderator=moderator,
            )
            await self._send_log_embed(after.guild, embed)

        before_timeout = getattr(before, "timed_out_until", None)
        after_timeout = getattr(after, "timed_out_until", None)
        if before_timeout != after_timeout:
            audit = await self._find_audit_entry(
                after.guild,
                discord.AuditLogAction.member_update,
                target_id=after.id,
            )
            if after_timeout is not None or audit is not None or (
                before_timeout is not None and before_timeout > datetime.now(UTC)
            ):
                moderator = audit[0] if audit is not None else None
                reason = audit[1] if audit is not None else None
                embed = build_member_timeout_embed(
                    after,
                    timed_out_until=after_timeout,
                    moderator=moderator,
                    reason=reason,
                )
                await self._send_log_embed(after.guild, embed)

    async def on_member_join(self, member: discord.Member) -> None:
        if not getattr(member, "bot", False):
            if member.guild.id == STAFF_SYNC_TARGET_GUILD_ID:
                await self._sync_staff_roles_for_user(member.id)
            elif member.guild.id == STAFF_SYNC_SOURCE_GUILD_ID:
                await self._sync_staff_roles_for_user(
                    member.id, source_role_ids={r.id for r in member.roles}
                )

        if not self._is_tracked_guild(member.guild):
            return
        embed = build_member_join_embed(member)
        await self._send_log_embed(member.guild, embed)

    async def on_member_remove(self, member: discord.Member) -> None:
        if (
            member.guild.id == STAFF_SYNC_SOURCE_GUILD_ID
            and not getattr(member, "bot", False)
        ):
            await self._sync_staff_roles_for_user(member.id, source_role_ids=frozenset())

        if not self._is_tracked_guild(member.guild):
            return
        kick_audit = await self._find_audit_entry(
            member.guild,
            discord.AuditLogAction.kick,
            target_id=member.id,
        )
        if kick_audit is not None:
            embed = build_member_kick_embed(member, moderator=kick_audit[0], reason=kick_audit[1])
            await self._send_log_embed(member.guild, embed)
            return

        ban_key = (member.guild.id, member.id)
        ban_ts = self._recent_bans.get(ban_key)
        if ban_ts is not None and (time.monotonic() - ban_ts) < 15.0:
            return
        ban_audit = await self._find_audit_entry(
            member.guild,
            discord.AuditLogAction.ban,
            target_id=member.id,
        )
        if ban_audit is not None:
            return

        embed = build_member_leave_embed(member)
        await self._send_log_embed(member.guild, embed)

    async def on_member_ban(self, guild: discord.Guild, user: discord.abc.User) -> None:
        if not self._is_tracked_guild(guild):
            return
        now = time.monotonic()
        if len(self._recent_bans) > 100:
            self._recent_bans = {
                k: ts for k, ts in self._recent_bans.items() if (now - ts) < 60.0
            }
        self._recent_bans[(guild.id, user.id)] = now

        audit = await self._find_audit_entry(
            guild,
            discord.AuditLogAction.ban,
            target_id=user.id,
        )
        moderator = audit[0] if audit is not None else None
        reason = audit[1] if audit is not None else None
        embed = build_member_ban_embed(user, moderator=moderator, reason=reason)
        await self._send_log_embed(guild, embed)

    async def on_member_unban(self, guild: discord.Guild, user: discord.abc.User) -> None:
        if not self._is_tracked_guild(guild):
            return
        audit = await self._find_audit_entry(
            guild,
            discord.AuditLogAction.unban,
            target_id=user.id,
        )
        moderator = audit[0] if audit is not None else None
        reason = audit[1] if audit is not None else None
        embed = build_member_unban_embed(user, moderator=moderator, reason=reason)
        await self._send_log_embed(guild, embed)

    async def on_guild_role_create(self, role: discord.Role) -> None:
        if not self._is_tracked_guild(role.guild):
            return
        creator = await self._find_audit_actor(
            role.guild,
            discord.AuditLogAction.role_create,
            target_id=role.id,
        )
        embed = build_role_create_embed(role, creator=creator)
        await self._send_log_embed(role.guild, embed)

    async def on_guild_role_delete(self, role: discord.Role) -> None:
        if not self._is_tracked_guild(role.guild):
            return
        deleter = await self._find_audit_actor(
            role.guild,
            discord.AuditLogAction.role_delete,
            target_id=role.id,
        )
        embed = build_role_delete_embed(role, deleter=deleter)
        await self._send_log_embed(role.guild, embed)

    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot or not self._is_tracked_guild(member.guild):
            return
        before_ch = before.channel
        after_ch = after.channel
        if before_ch == after_ch:
            return

        key = (member.guild.id, member.id)
        if before_ch is None and after_ch is not None:
            self._voice_sessions[key] = time.monotonic()
            embed = build_voice_join_embed(member, after_ch)
            await self._send_log_embed(member.guild, embed)
        elif before_ch is not None and after_ch is None:
            joined_at = self._voice_sessions.pop(key, None)
            duration = (time.monotonic() - joined_at) if joined_at is not None else None
            embed = build_voice_leave_embed(member, before_ch, duration_seconds=duration)
            await self._send_log_embed(member.guild, embed)
        elif before_ch is not None and after_ch is not None and before_ch.id != after_ch.id:
            if key not in self._voice_sessions:
                self._voice_sessions[key] = time.monotonic()
            embed = build_voice_move_embed(member, before_ch, after_ch)
            await self._send_log_embed(member.guild, embed)

    async def _upsert_channel_message(
        self,
        channel_id: int,
        cached_message_id: int | None,
        embed: discord.Embed,
        logo_file: discord.File | None = None,
        *,
        files: list[discord.File] | None = None,
        view: discord.ui.View | None = None,
    ) -> int | None:
        channel = self.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(channel_id)
            except discord.DiscordException as exc:
                logger.warning("Не удалось получить канал %s: %s", channel_id, exc)
                return cached_message_id

        if not isinstance(channel, discord.TextChannel):
            logger.warning("Канал %s не является текстовым каналом.", channel_id)
            return cached_message_id

        attachments = (
            list(files) if files is not None else ([logo_file] if logo_file else [])
        )

        if cached_message_id is not None:
            try:
                msg = await channel.fetch_message(cached_message_id)
                await msg.edit(embed=embed, attachments=attachments, view=view)
                return cached_message_id
            except discord.NotFound:
                cached_message_id = None
            except discord.DiscordException as exc:
                logger.warning("Ошибка редактирования сообщения статуса в %s: %s", channel_id, exc)
                return cached_message_id

        try:
            async for msg in channel.history(limit=20):
                if (
                    self.user
                    and msg.author.id == self.user.id
                    and msg.interaction_metadata is None
                ):
                    await msg.edit(embed=embed, attachments=attachments, view=view)
                    return msg.id

            send_kwargs: dict[str, object] = {"embed": embed}
            if attachments:
                send_kwargs["files"] = attachments
            if view is not None:
                send_kwargs["view"] = view
            sent = await channel.send(**send_kwargs)  # type: ignore[arg-type]
            return sent.id
        except discord.DiscordException as exc:
            logger.warning("Ошибка отправки/обновления статуса в канале %s: %s", channel_id, exc)
            return cached_message_id

    @tasks.loop(seconds=60)
    async def status_update_loop(self) -> None:
        try:
            status = await self.query_server(include_players=False)
            presence_text = build_presence_text(status)
            if presence_text != self._last_presence_text:
                activity = discord.Activity(
                    type=discord.ActivityType.watching,
                    name=presence_text,
                )
                discord_status = discord.Status.online if status.online else discord.Status.dnd
                await self.change_presence(status=discord_status, activity=activity)
                self._last_presence_text = presence_text

            if self.config.enable_stats:
                now_ts = time.time()
                if now_ts - self._last_stats_sample_ts >= STATS_SAMPLE_INTERVAL_SECONDS:
                    await asyncio.to_thread(
                        record_sample, STATS_DB_FILE, status, ts=int(now_ts)
                    )
                    self._last_stats_sample_ts = now_ts
        except Exception as exc:
            logger.exception("Ошибка в цикле обновления статуса: %s", exc)

    @status_update_loop.before_loop
    async def before_status_update_loop(self) -> None:
        await self.wait_until_ready()

    @tasks.loop(seconds=300)
    async def live_status_loop(self) -> None:
        if not self.config.live_status_channel_id:
            return
        try:
            if self.config.enable_stats:
                embed, files = await self.build_stats_payload(24)
                view = StatsPeriodView(self, active_hours=24)
                self._live_status_message_id = await self._upsert_channel_message(
                    self.config.live_status_channel_id,
                    self._live_status_message_id,
                    embed,
                    files=files,
                    view=view,
                )
            else:
                status = await self.query_server(include_players=False)
                logo_file, icon_url = _get_logo_file()
                embed = build_live_status_embed(status, icon_url=icon_url)
                self._live_status_message_id = await self._upsert_channel_message(
                    self.config.live_status_channel_id,
                    self._live_status_message_id,
                    embed,
                    logo_file,
                )
        except Exception as exc:
            logger.exception("Ошибка в цикле live-статуса: %s", exc)

    @live_status_loop.before_loop
    async def before_live_status_loop(self) -> None:
        await self.wait_until_ready()

    @tasks.loop(seconds=60)
    async def vk_feed_loop(self) -> None:
        if not self.config.vk_token or not self.config.vk_channel_id:
            return
        try:
            posts = await fetch_vk_posts(self.config.vk_domain, self.config.vk_token, count=5)
        except Exception as exc:
            logger.warning("Ошибка получения постов ВК (%s): %s", self.config.vk_domain, exc)
            return

        max_post_id = max((post.post_id for post in posts), default=0)
        if self._vk_last_post_id is None:
            self._vk_last_post_id = max_post_id
            save_last_vk_post_id(VK_STATE_FILE, max_post_id)
            logger.info(
                "Инициализирован VK-парсер для %s (последний пост id=%d)",
                self.config.vk_domain,
                max_post_id,
            )
            return

        if not posts:
            return

        new_posts = sorted(
            (post for post in posts if post.post_id > self._vk_last_post_id),
            key=lambda p: p.post_id,
        )
        if not new_posts:
            return

        channel_id = self.config.vk_channel_id
        channel = self.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(channel_id)
            except discord.DiscordException as exc:
                logger.warning("Не удалось получить канал ВК-новостей %s: %s", channel_id, exc)
                return

        if not isinstance(channel, discord.TextChannel):
            logger.warning("Канал %s не является текстовым каналом.", channel_id)
            return

        content = "@everyone" if self.config.vk_ping_everyone else None
        allowed_mentions = discord.AllowedMentions(everyone=self.config.vk_ping_everyone)

        for post in new_posts:
            logo_file, icon_url = _get_logo_file()
            embed = build_vk_post_embed(post, icon_url=icon_url)
            try:
                if logo_file:
                    await channel.send(
                        content=content,
                        embed=embed,
                        file=logo_file,
                        allowed_mentions=allowed_mentions,
                    )
                else:
                    await channel.send(
                        content=content,
                        embed=embed,
                        allowed_mentions=allowed_mentions,
                    )
                self._vk_last_post_id = post.post_id
                save_last_vk_post_id(VK_STATE_FILE, post.post_id)
                logger.info("Опубликован новый пост ВК id=%d в канал %s", post.post_id, channel_id)
            except discord.DiscordException as exc:
                logger.warning("Ошибка отправки поста ВК id=%d в %s: %s", post.post_id, channel_id, exc)
                break

    @vk_feed_loop.before_loop
    async def before_vk_feed_loop(self) -> None:
        await self.wait_until_ready()


def main() -> int:
    try:
        config = load_config(require_token=True)
    except ValueError as exc:
        logger.error("%s", exc)
        return 1

    bot = GModStatusBot(config)
    try:
        bot.run(config.discord_token, log_handler=None)
    except discord.LoginFailure:
        logger.error("Неверный DISCORD_TOKEN. Проверьте токен в файле .env.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
