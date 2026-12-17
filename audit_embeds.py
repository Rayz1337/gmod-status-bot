from __future__ import annotations

from datetime import UTC, datetime

import discord


RED_COLOR = discord.Color(0xEF4444)
GREEN_COLOR = discord.Color(0x22C55E)
BLUE_COLOR = discord.Color(0x3B82F6)
AMBER_COLOR = discord.Color(0xF59E0B)

MAX_FIELD_LEN = 1024


def truncate_field(text: str, limit: int = MAX_FIELD_LEN) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def format_voice_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}ч {minutes:02d}м {secs:02d}с"
    if minutes > 0:
        return f"{minutes}м {secs:02d}с"
    return f"{secs}с"


def _set_member_author(embed: discord.Embed, member: discord.abc.User) -> None:
    avatar = getattr(member, "display_avatar", None)
    icon_url = avatar.url if avatar is not None else None
    name = getattr(member, "display_name", str(member))
    if icon_url:
        embed.set_author(name=name, icon_url=icon_url)
    else:
        embed.set_author(name=name)


def _format_message_content(message: discord.Message) -> str:
    parts: list[str] = []
    if message.content:
        parts.append(message.content)
    attachments = getattr(message, "attachments", None) or []
    if attachments:
        names = ", ".join(a.filename for a in attachments)
        parts.append(f"[Вложения: {names}]")
    stickers = getattr(message, "stickers", None) or []
    if stickers:
        names = ", ".join(s.name for s in stickers)
        parts.append(f"[Стикеры: {names}]")
    text = "\n".join(parts).strip()
    return truncate_field(text) if text else "*Пусто*"


def build_message_delete_embed(
    message: discord.Message,
    *,
    deleter: discord.abc.User | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title="🗑️ Сообщение удалено",
        color=RED_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, message.author)

    if deleter is not None and deleter.id != message.author.id:
        deleter_text = deleter.mention
    else:
        deleter_text = "Автор"

    embed.add_field(name="Автор", value=message.author.mention, inline=True)
    embed.add_field(name="Удалил", value=deleter_text, inline=True)
    embed.add_field(name="Канал", value=message.channel.mention, inline=True)
    embed.add_field(name="Контент", value=_format_message_content(message), inline=False)
    return embed


def build_message_edit_embed(
    before: discord.Message,
    after: discord.Message,
) -> discord.Embed:
    embed = discord.Embed(
        title="✏️ Сообщение отредактировано",
        color=AMBER_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, after.author)
    embed.add_field(name="Автор", value=after.author.mention, inline=True)
    embed.add_field(name="Канал", value=after.channel.mention, inline=True)
    jump_url = getattr(after, "jump_url", None)
    if jump_url:
        embed.add_field(name="Сообщение", value=f"[Перейти]({jump_url})", inline=True)
    embed.add_field(name="Было", value=_format_message_content(before), inline=False)
    embed.add_field(name="Стало", value=_format_message_content(after), inline=False)
    return embed


def build_member_roles_embed(
    member: discord.Member,
    *,
    added_roles: list[discord.Role],
    removed_roles: list[discord.Role],
    moderator: discord.abc.User | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title="🎭 Изменение ролей",
        color=BLUE_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, member)
    embed.add_field(name="Участник", value=member.mention, inline=True)
    embed.add_field(
        name="Изменил",
        value=moderator.mention if moderator is not None else "Неизвестно",
        inline=True,
    )
    if added_roles:
        embed.add_field(
            name="Выданы",
            value=truncate_field(" ".join(role.mention for role in added_roles)),
            inline=False,
        )
    if removed_roles:
        embed.add_field(
            name="Сняты",
            value=truncate_field(" ".join(role.mention for role in removed_roles)),
            inline=False,
        )
    return embed


def build_role_delete_embed(
    role: discord.Role,
    *,
    deleter: discord.abc.User | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title="🗑️ Роль удалена",
        color=RED_COLOR,
        timestamp=datetime.now(UTC),
    )
    embed.add_field(name="Название", value=truncate_field(role.name), inline=True)
    embed.add_field(
        name="Удалил",
        value=deleter.mention if deleter is not None else "Неизвестно",
        inline=True,
    )
    return embed


def build_voice_join_embed(
    member: discord.Member,
    channel: discord.abc.GuildChannel,
) -> discord.Embed:
    embed = discord.Embed(
        title="🔊 Вход в голос",
        color=GREEN_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, member)
    embed.add_field(name="Пользователь", value=member.mention, inline=True)
    embed.add_field(name="Канал", value=channel.mention, inline=True)
    return embed


def build_voice_leave_embed(
    member: discord.Member,
    channel: discord.abc.GuildChannel,
    *,
    duration_seconds: float | None = None,
) -> discord.Embed:
    title = "🔇 Выход из голоса"
    if duration_seconds is not None:
        title = f"🔇 Выход из голоса ({format_voice_duration(duration_seconds)})"

    embed = discord.Embed(
        title=title,
        color=RED_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, member)
    embed.add_field(name="Пользователь", value=member.mention, inline=True)
    embed.add_field(name="Канал", value=channel.mention, inline=True)
    return embed


def build_voice_move_embed(
    member: discord.Member,
    before_channel: discord.abc.GuildChannel,
    after_channel: discord.abc.GuildChannel,
) -> discord.Embed:
    embed = discord.Embed(
        title="🔄 Перемещение",
        color=BLUE_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, member)
    embed.add_field(name="Пользователь", value=member.mention, inline=True)
    embed.add_field(name="Из", value=before_channel.mention, inline=True)
    embed.add_field(name="В", value=after_channel.mention, inline=True)
    return embed


def build_member_timeout_embed(
    member: discord.Member,
    *,
    timed_out_until: datetime | None,
    moderator: discord.abc.User | None = None,
    reason: str | None = None,
) -> discord.Embed:
    if timed_out_until is not None:
        embed = discord.Embed(
            title="⏳ Выдан таймаут",
            color=AMBER_COLOR,
            timestamp=datetime.now(UTC),
        )
        _set_member_author(embed, member)
        embed.add_field(name="Участник", value=member.mention, inline=True)
        embed.add_field(
            name="Выдал",
            value=moderator.mention if moderator is not None else "Неизвестно",
            inline=True,
        )
        ts = int(timed_out_until.timestamp())
        embed.add_field(name="До", value=f"<t:{ts}:f> (<t:{ts}:R>)", inline=True)
    else:
        embed = discord.Embed(
            title="🔊 Таймаут снят",
            color=GREEN_COLOR,
            timestamp=datetime.now(UTC),
        )
        _set_member_author(embed, member)
        embed.add_field(name="Участник", value=member.mention, inline=True)
        embed.add_field(
            name="Снял",
            value=moderator.mention if moderator is not None else "Неизвестно",
            inline=True,
        )

    if reason:
        embed.add_field(name="Причина", value=truncate_field(reason), inline=False)
    return embed


def build_member_kick_embed(
    member: discord.abc.User,
    *,
    moderator: discord.abc.User | None = None,
    reason: str | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title="👢 Кик с сервера",
        color=AMBER_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, member)
    embed.add_field(name="Участник", value=member.mention, inline=True)
    embed.add_field(
        name="Кикнул",
        value=moderator.mention if moderator is not None else "Неизвестно",
        inline=True,
    )
    if reason:
        embed.add_field(name="Причина", value=truncate_field(reason), inline=False)
    return embed


def build_member_ban_embed(
    user: discord.abc.User,
    *,
    moderator: discord.abc.User | None = None,
    reason: str | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title="🔨 Бан на сервере",
        color=RED_COLOR,
        timestamp=datetime.now(UTC),
    )
    _set_member_author(embed, user)
    embed.add_field(name="Пользователь", value=user.mention, inline=True)
    embed.add_field(
        name="Забанил",
        value=moderator.mention if moderator is not None else "Неизвестно",
        inline=True,
    )
    if reason:
        embed.add_field(name="Причина", value=truncate_field(reason), inline=False)
    return embed
