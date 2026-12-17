from __future__ import annotations

import asyncio
import logging
import math
import sys
import time
from logging.handlers import RotatingFileHandler

import discord
from discord.ext import commands, tasks

from config import BASE_DIR, BotConfig, load_config
from embeds import (
    LOGO_ATTACHMENT_URL,
    build_live_status_embed,
    build_players_embed,
    build_presence_text,
    build_status_embed,
)
from gmod_query import ServerStatus, fetch_server_status


LOG_FILE = BASE_DIR / "bot.log"
LOGO_PATH = BASE_DIR / "assets" / "logo.png"
REFRESH_COOLDOWN_SECONDS = 10.0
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


class GModStatusBot(commands.Bot):
    def __init__(self, config: BotConfig) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.config = config
        self._last_presence_text: str | None = None
        self._live_status_message_id: int | None = None
        self._players_query_lock = asyncio.Lock()
        self._players_cache: tuple[float, ServerStatus] | None = None
        self._register_commands()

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

    def _register_commands(self) -> None:
        @self.tree.command(
            name="online",
            description="Показать текущий онлайн и топ-10 активных сессий Garry's Mod",
        )
        async def online_cmd(interaction: discord.Interaction) -> None:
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

    async def setup_hook(self) -> None:
        self.add_view(PlayersRefreshView(self))

        if self.config.guild_id:
            guild = discord.Object(id=self.config.guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(
                "Синхронизировано %d slash-команд для guild=%s", len(synced), self.config.guild_id
            )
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

    async def on_ready(self) -> None:
        logger.info(
            "Бот запущен как %s (id=%s). Отслеживаемый сервер: %s",
            self.user,
            self.user.id if self.user else "?",
            self.config.server_address,
        )

    async def _upsert_channel_message(
        self,
        channel_id: int,
        cached_message_id: int | None,
        embed: discord.Embed,
        logo_file: discord.File | None,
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

        attachments = [logo_file] if logo_file else []

        if cached_message_id is not None:
            try:
                msg = await channel.fetch_message(cached_message_id)
                await msg.edit(embed=embed, attachments=attachments, view=None)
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
                    await msg.edit(embed=embed, attachments=attachments, view=None)
                    return msg.id

            if logo_file:
                sent = await channel.send(embed=embed, file=logo_file)
            else:
                sent = await channel.send(embed=embed)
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
