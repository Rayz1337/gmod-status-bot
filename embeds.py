from __future__ import annotations

from datetime import UTC, datetime

import discord

from gmod_query import ServerStatus, clean_server_name, format_duration, format_hms
from stats_store import StatsSummary
from vk_feed import VkPost


EMBED_COLOR = discord.Color(0xFFA000)
OFFLINE_COLOR = discord.Color.red()
LOGO_ATTACHMENT_URL = "attachment://logo.png"
PROMO_ATTACHMENT_URL = "attachment://promo.jpg"
STATS_CHART_ATTACHMENT_URL = "attachment://stats.png"
PROMO_CONNECT_URL = "https://vk.cc/ap7VYk"
RANK_BADGES = ("🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟")
MAX_PLAYERS_IN_EMBED = 35
RULES_EMBED_TITLE = "📌 Уведомления об изменениях правил"


def build_presence_text(status: ServerStatus) -> str:
    if not status.online:
        return "Сервер оффлайн | WayZer's Role Play | Быстрая загрузка"
    return f"{status.player_count} / {status.max_players} | WayZer's Role Play | Быстрая загрузка"


def build_status_embed(
    status: ServerStatus,
    *,
    icon_url: str | None = LOGO_ATTACHMENT_URL,
) -> discord.Embed:
    if not status.online:
        embed = discord.Embed(
            title="Сервер Garry's Mod недоступен",
            description=status.error or "Не удалось получить ответ от сервера.",
            color=OFFLINE_COLOR,
        )
        embed.add_field(name="IP-адрес", value=f"`{status.address}`", inline=True)
        if icon_url:
            embed.set_thumbnail(url=icon_url)
        return embed

    lines = [
        f"📈 **Текущий онлайн:** `{status.player_count} / {status.max_players}`",
        "",
        "🏆 **Топ-10 активных сессий**",
    ]

    top_players = status.players[:10]
    if top_players:
        for idx, player in enumerate(top_players):
            badge = RANK_BADGES[idx]
            safe_name = discord.utils.escape_markdown(player.name)
            duration_str = format_hms(player.duration_seconds)
            lines.append(f"{badge} **{safe_name}** - *{duration_str}*")
    elif status.player_count == 0:
        lines.append("*Сейчас на сервере нет игроков.*")
    else:
        lines.append("*Список игроков временно недоступен.*")

    embed = discord.Embed(
        title=clean_server_name(status.server_name),
        description="\n".join(lines),
        color=EMBED_COLOR,
    )
    if icon_url:
        embed.set_thumbnail(url=icon_url)
    return embed


def build_live_status_embed(
    status: ServerStatus,
    *,
    icon_url: str | None = LOGO_ATTACHMENT_URL,
) -> discord.Embed:
    now = datetime.now(UTC)
    if not status.online:
        embed = discord.Embed(
            title="Сервер Garry's Mod недоступен",
            description=f"**Статус:** Оффлайн\n`{status.address}`",
            color=OFFLINE_COLOR,
            timestamp=now,
        )
    else:
        embed = discord.Embed(
            title=clean_server_name(status.server_name),
            description=f"**Онлайн:** `{status.player_count} / {status.max_players}`",
            color=EMBED_COLOR,
            timestamp=now,
        )

    if icon_url:
        embed.set_author(name="Мониторинг сервера", icon_url=icon_url)
    else:
        embed.set_author(name="Мониторинг сервера")
    embed.set_footer(text="Обновлено")
    return embed


def build_players_embed(
    status: ServerStatus,
    *,
    icon_url: str | None = LOGO_ATTACHMENT_URL,
) -> discord.Embed:
    if not status.online:
        embed = discord.Embed(
            title="Сервер Garry's Mod недоступен",
            description=status.error or "Не удалось получить список игроков.",
            color=OFFLINE_COLOR,
        )
        embed.add_field(name="IP-адрес", value=f"`{status.address}`", inline=True)
        return embed

    lines: list[str] = []
    for idx, player in enumerate(status.players[:MAX_PLAYERS_IN_EMBED], start=1):
        duration_str = format_duration(player.duration_seconds)
        safe_name = discord.utils.escape_markdown(player.name)
        lines.append(f"`{idx:>2}.` **{safe_name}** — `{duration_str}`")

    if not lines:
        if status.player_count == 0:
            description = "Сейчас на сервере никого нет."
        else:
            description = (
                f"На сервере **{status.player_count}/{status.max_players}** игроков, "
                "но сервер не вернул поимённый список."
            )
    else:
        description = "\n".join(lines)
        remaining = len(status.players) - len(lines)
        if remaining > 0:
            description += f"\n\n*...и ещё {remaining} игроков*"

    embed = discord.Embed(
        title=f"👥 Игроки на сервере ({status.player_count}/{status.max_players})",
        description=description[:4096],
        color=EMBED_COLOR,
    )
    embed.add_field(name="Сервер", value=clean_server_name(status.server_name), inline=False)
    embed.add_field(name="Карта", value=f"`{status.map_name}`", inline=True)
    embed.add_field(name="IP-адрес", value=f"`{status.address}`", inline=True)
    if icon_url:
        embed.set_thumbnail(url=icon_url)
    return embed


def build_rules_notify_embed(*, icon_url: str | None = LOGO_ATTACHMENT_URL) -> discord.Embed:
    embed = discord.Embed(
        title=RULES_EMBED_TITLE,
        description="Нажми на кнопку ниже, чтобы получать уведомления об обновлении правил сервера.",
        color=EMBED_COLOR,
    )
    if icon_url:
        embed.set_footer(text="WayZer Rules • Уведомления", icon_url=icon_url)
    else:
        embed.set_footer(text="WayZer Rules • Уведомления")
    return embed


def build_vk_post_embed(
    post: VkPost,
    *,
    icon_url: str | None = LOGO_ATTACHMENT_URL,
) -> discord.Embed:
    description = post.text or "*Публикация без текста*"
    if len(description) > 4096:
        description = description[:4093] + "..."

    embed = discord.Embed(
        title="✨ Новая публикация ВКонтакте",
        url=post.url,
        description=description,
        color=EMBED_COLOR,
        timestamp=datetime.fromtimestamp(post.date, tz=UTC),
    )
    if post.image_url:
        embed.set_image(url=post.image_url)
    if icon_url:
        embed.set_footer(text="WayZer Feed", icon_url=icon_url)
    else:
        embed.set_footer(text="WayZer Feed")
    return embed


def build_promo_embed(
    *,
    code: str,
    reward_type: str,
    amount: int,
    expires: str,
    limit: str = "без ограничений",
    icon_url: str | None = LOGO_ATTACHMENT_URL,
    banner_url: str | None = PROMO_ATTACHMENT_URL,
) -> discord.Embed:
    expires_clean = expires.strip()
    if expires_clean and not expires_clean.lower().startswith("до "):
        expires_clean = f"до {expires_clean}"

    embed = discord.Embed(
        title="🎁 НОВЫЙ ПРОМОКОД",
        description="Скорее заходи на сервер и активируй свежий бонус!",
        color=EMBED_COLOR,
    )
    embed.add_field(name="🎫 Награда", value=f"**{amount}** {reward_type}", inline=True)
    embed.add_field(name="🔑 Код", value=f"`{code.strip()}`", inline=True)
    embed.add_field(name="📊 Лимит", value=limit.strip() or "без ограничений", inline=True)
    embed.add_field(name="⏳ Срок действия", value=expires_clean, inline=False)
    embed.add_field(
        name="🔗 Подключение",
        value=f"**IP:** `darkrp.wayzer.ru`\n**Ссылка:** [кликнуть]({PROMO_CONNECT_URL})",
        inline=False,
    )
    if banner_url:
        embed.set_image(url=banner_url)
    if icon_url:
        embed.set_footer(text="WayZer Promo • Приятной игры!", icon_url=icon_url)
    else:
        embed.set_footer(text="WayZer Promo • Приятной игры!")
    return embed


def _period_short_label(period_hours: int) -> str:
    if period_hours >= 24 and period_hours % 24 == 0:
        days = period_hours // 24
        if days == 1:
            return "24ч"
        return f"{days}д"
    return f"{period_hours}ч"


def _period_full_label(period_hours: int) -> str:
    if period_hours == 24:
        return "24 часа"
    if period_hours == 168:
        return "7 дней"
    if period_hours == 720:
        return "30 дней"
    return f"{period_hours} ч."


def build_stats_embed(
    status: ServerStatus,
    summary: StatsSummary,
    *,
    chart_url: str | None = STATS_CHART_ATTACHMENT_URL,
    icon_url: str | None = LOGO_ATTACHMENT_URL,
) -> discord.Embed:
    """Build the Discord embed for `/stats` with summary metrics and chart image."""
    period_short = _period_short_label(summary.period_hours)
    period_full = _period_full_label(summary.period_hours)

    server_title = (
        clean_server_name(status.server_name)
        if status.online
        else "WayZer's Role Play"
    )
    embed = discord.Embed(
        title=f"📊 Статистика онлайна • {server_title}",
        color=EMBED_COLOR if status.online else OFFLINE_COLOR,
        timestamp=discord.utils.utcnow(),
    )

    now_text = (
        f"**{status.player_count} / {status.max_players}**"
        if status.online
        else "Офлайн"
    )
    record_text = (
        f"**{summary.record_players}** игроков"
        if summary.record_ts is not None
        else "—"
    )
    map_text = f"`{status.map_name}`" if status.online and status.map_name else "—"
    uptime_text = f"**{summary.uptime_pct:.1f}%**" if summary.sample_count > 0 else "—"
    peak_text = f"**{summary.peak_players}** игроков" if summary.sample_count > 0 else "—"
    avg_text = f"**{summary.avg_players}** игроков" if summary.sample_count > 0 else "—"

    embed.add_field(name="🟢 Сейчас", value=now_text, inline=True)
    embed.add_field(name=f"🔥 Пик за {period_short}", value=peak_text, inline=True)
    embed.add_field(name=f"📈 Средний ({period_short})", value=avg_text, inline=True)
    embed.add_field(name="🏆 Рекорд сервера", value=record_text, inline=True)
    embed.add_field(name="🗺️ Карта", value=map_text, inline=True)
    embed.add_field(name=f"⚡ Аптайм ({period_short})", value=uptime_text, inline=True)

    if chart_url:
        embed.set_image(url=chart_url)

    footer_text = f"WayZer Stats • Период: {period_full}"
    if icon_url:
        embed.set_footer(text=footer_text, icon_url=icon_url)
    else:
        embed.set_footer(text=footer_text)
    return embed
