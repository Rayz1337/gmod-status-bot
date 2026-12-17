# 🎮 WayZer GMod Status Bot

Discord-бот для мониторинга игрового сервера **Garry's Mod** (`46.174.54.203:27015`) по протоколу **Source Engine Query (A2S)**.

---

## ✨ Возможности

- **Живой статус в профиле бота** — автоматически обновляется каждые `60` секунд в формате:
  `Смотрит X / 128 | WayZer's Role Play | Быстрая загрузка`
- **Компактный лайв-статус каждые 5 минут** (`LIVE_STATUS_CHANNEL_ID`) — обновляет короткую карточку с текущим онлайном в отдельном канале мониторинга.
- **Логи событий сервера** (`LOG_CHANNEL_ID`) — отправка embed-уведомлений об удалении/редактировании сообщений, изменении и удалении ролей, входе/выходе (с общим временем в войсе) и перемещении в голосовых каналах.
- **Подписка на правила** (`RULES_CHANNEL_ID` + `RULES_ROLE_ID`) — одноразовая публикация карточки с кнопкой выдачи/снятия роли уведомлений о правилах (создаётся только если сообщения ещё нет).
- **Slash-команды Discord** (статичные ответы без автообновления):
  - `/online` — карточка текущего онлайна и Топ-10 активных сессий (`🥇`, `🥈`, `🥉`, `4️⃣`–`🔟`).
  - `/players` — полный список игроков на сервере с длительностью сессии и кнопкой `🔄 Обновить список`.
- **Логирование в файл** — ротируемый лог в `bot.log` (UTF-8, до 1 МБ × 3 резервные копии).

---

## 📦 Используемые библиотеки

| Библиотека | Назначение |
|---|---|
| [`discord.py`](https://github.com/Rapptz/discord.py) (`2.7.1`) | Асинхронный клиент Discord API, slash-команды (`app_commands`), Embed-карточки, UI-кнопки и фоновые задачи (`discord.ext.tasks`). |
| [`python-a2s`](https://github.com/Yepoleb/python-a2s) (`1.4.2`) | Асинхронные UDP-запросы `A2S_INFO` и `A2S_PLAYER` к серверам Source Engine (получение онлайна, карты, режима, пинга и списка игроков с поддержкой challenge-рукопожатия). |
| [`python-dotenv`](https://github.com/theskumar/python-dotenv) (`1.2.4`) | Загрузка конфигурации и токенов из файла `.env`. |
| [`pytest`](https://github.com/pytest-dev/pytest) (`9.2.0`) | Модульное тестирование парсинга конфига, опроса сервера (с моками), форматирования Embed-сообщений и регистрации команд. |

> Также используется стандартная библиотека Python 3.13 (`asyncio`, `dataclasses`, `logging.handlers`, `datetime`, `pathlib`).

---

## 🗂 Структура проекта

```text
gmod_status_bot/
├── assets/
│   └── logo.png          # Иконка сервера для Embed-карточек
├── tests/
│   └── test_bot.py       # Unit-тесты (pytest)
├── bot.py                # Точка входа, slash-команды, логирование событий и фоновые циклы
├── config.py             # Загрузка и валидация переменных окружения
├── embeds.py             # Сборка Embed-карточек статуса сервера и онлайна
├── audit_embeds.py       # Сборка Embed-карточек для канала логов (сообщения, роли, войс)
├── gmod_query.py         # Асинхронный клиент опроса Garry's Mod (A2S)
├── check_server.py       # Скрипт быстрой проверки опроса сервера без Discord
├── requirements.txt      # Зафиксированные зависимости проекта
├── .env.example          # Шаблон конфигурации
└── .gitignore            # Исключения для Git (.env, .venv, логи и кэш)
```

---

## 🚀 Установка и запуск

### 1. Клонирование и виртуальное окружение

```powershell
git clone https://github.com/Rayz1337/gmod-status-bot.git
cd gmod-status-bot

python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 2. Создание файла `.env`

Скопируйте `.env.example` в `.env` и заполните параметры:

```powershell
Copy-Item .env.example .env
```

Основные переменные в `.env`:

```env
DISCORD_TOKEN=ваш_токен_бота
GMOD_SERVER_HOST=46.174.54.203
GMOD_SERVER_PORT=27015
UPDATE_INTERVAL=60
LIVE_STATUS_INTERVAL=300
QUERY_TIMEOUT=5.0
LIVE_STATUS_CHANNEL_ID=
LOG_CHANNEL_ID=
RULES_CHANNEL_ID=
RULES_ROLE_ID=
GUILD_ID=
```

- `LIVE_STATUS_CHANNEL_ID` — ID канала для компактного автообновляемого лайв-статуса раз в 5 минут.
- `LOG_CHANNEL_ID` — ID канала логов (требуются права на чтение канала/отправку/embed и «Просмотр журнала аудита»).
- `RULES_CHANNEL_ID` и `RULES_ROLE_ID` — ID канала для кнопки правил и ID выдаваемой роли (требуется `Manage Roles`, роль бота должна быть выше выдаваемой).
- `GUILD_ID` — ID Discord-сервера для мгновенной синхронизации slash-команд.

### 3. Права бота в Discord Developer Portal

При генерации ссылки приглашения (**OAuth2 → URL Generator**) отметьте:
- **Scopes**: `bot`, `applications.commands`
- **Bot Permissions**: `Send Messages`, `Embed Links`, `Attach Files`, `Read Message History`, `View Audit Log`, `Manage Roles`
- **Privileged Gateway Intents** (во вкладке **Bot**): `Server Members Intent`, `Message Content Intent`

### 4. Проверка и запуск

Проверка опроса игрового сервера (без запуска Discord-бота):

```powershell
.\.venv\Scripts\python.exe check_server.py
```

Запуск Discord-бота:

```powershell
.\.venv\Scripts\python.exe bot.py
```

---

## 🧪 Тестирование

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
