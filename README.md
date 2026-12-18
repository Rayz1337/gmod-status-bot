# 🎮 WayZer GMod Status Bot

Discord-бот для мониторинга игрового сервера **Garry's Mod** (`46.174.54.203:27015`) по протоколу **Source Engine Query (A2S)**.

---

## ✨ Возможности

- **Живой статус в профиле бота** — автоматически обновляется каждые `60` секунд в формате:
  `Смотрит X / 128 | WayZer's Role Play | Быстрая загрузка`
- **Компактный лайв-статус каждые 5 минут** (`LIVE_STATUS_CHANNEL_ID`) — обновляет короткую карточку с текущим онлайном в отдельном канале мониторинга.
- **Логи событий сервера** (`LOG_CHANNEL_ID`) — отправка embed-уведомлений об удалении, редактировании и массовой очистке сообщений, создании/удалении и изменении ролей, смене никнейма, входе/выходе участников, выдаче/снятии таймаутов, киках, банах/разбанах, входе/выходе (с общим временем в войсе) и перемещении в голосовых каналах.
- **Подписка на правила** (`RULES_CHANNEL_ID` + `RULES_ROLE_ID`) — одноразовая публикация карточки с кнопкой выдачи/снятия роли уведомлений о правилах (создаётся только если сообщения ещё нет).
- **Синхронизация ролей администрации** — автоматически синхронизирует роли (`Организатор мероприятий`, `Helper`, `Moder`, `Admin`, `Разбирающий жалобы на форуме`) с сервера администрации (`404898041473007616`) на основной сервер (`275515018282532865`), включая снятие ролей при удалении роли или выходе/исключении из сервера администрации.
- **Парсер постов ВКонтакте** (`VK_TOKEN` + `VK_CHANNEL_ID`) — отслеживает новые публикации в группе `vk.ru/rpwayzer` и отправляет их в Discord (с картинкой, ссылкой на пост и `@everyone` при включении `VK_PING_EVERYONE`).
- **Slash-команды Discord**:
  - `/online` — карточка текущего онлайна и Топ-10 активных сессий (`🥇`, `🥈`, `🥉`, `4️⃣`–`🔟`).
  - `/players` — полный список игроков на сервере с длительностью сессии и кнопкой `🔄 Обновить список`.
  - `/promo` — публикация карточки нового промокода с баннером, наградой (рубли/кейсы), кодом, сроком действия и `@everyone` (доступна администраторам с правом `Manage Server`).
- **График онлайна в канале статуса** (`ENABLE_STATS=true`) — при включённом тумблере бот каждые 5 минут записывает историю онлайна в `stats.db` и обновляет в `LIVE_STATUS_CHANNEL_ID` карточку с PNG-графиком и кнопками переключения периода (`24 часа`, `7 дней`, `30 дней`).
- **Логирование в файл** — ротируемый лог в `bot.log` (UTF-8, до 1 МБ × 3 резервные копии).

---

## 📦 Используемые библиотеки

| Библиотека | Назначение |
|---|---|
| [`discord.py`](https://github.com/Rapptz/discord.py) (`2.7.1`) | Асинхронный клиент Discord API, slash-команды (`app_commands`), Embed-карточки, UI-кнопки и фоновые задачи (`discord.ext.tasks`). |
| [`Pillow`](https://python-pillow.org/) (`13.0.0`) | Генерация PNG-графиков онлайна для команды `/stats`. |
| [`python-a2s`](https://github.com/Yepoleb/python-a2s) (`1.4.2`) | Асинхронные UDP-запросы `A2S_INFO` и `A2S_PLAYER` к серверам Source Engine (получение онлайна, карты, режима, пинга и списка игроков с поддержкой challenge-рукопожатия). |
| [`python-dotenv`](https://github.com/theskumar/python-dotenv) (`1.2.4`) | Загрузка конфигурации и токенов из файла `.env`. |
| [`pytest`](https://github.com/pytest-dev/pytest) (`9.2.0`) | Модульное тестирование парсинга конфига, опроса сервера (с моками), форматирования Embed-сообщений и регистрации команд. |

> Также используется стандартная библиотека Python 3.13 (`asyncio`, `dataclasses`, `logging.handlers`, `datetime`, `pathlib`).

---

## 🗂 Структура проекта

```text
gmod_status_bot/
├── assets/
│   ├── logo.png          # Иконка сервера для Embed-карточек
│   └── promo.jpg         # Баннер для карточек промокодов (/promo)
├── tests/
│   └── test_bot.py       # Unit-тесты (pytest)
├── bot.py                # Точка входа, slash-команды, логирование событий и фоновые циклы
├── config.py             # Загрузка и валидация переменных окружения
├── embeds.py             # Сборка Embed-карточек статуса сервера и онлайна
├── audit_embeds.py       # Сборка Embed-карточек для канала логов (сообщения, роли, войс)
├── gmod_query.py         # Асинхронный клиент опроса Garry's Mod (A2S)
├── role_sync.py          # Маппинг и расчёт синхронизации ролей между серверами
├── stats_store.py        # Хранение истории онлайна в SQLite (stats.db)
├── stats_chart.py        # Генерация PNG-графика онлайна в стиле WayZer (Pillow)
├── vk_feed.py            # Клиент VK API (wall.get) и хранение ID последнего поста
├── check_server.py       # Скрипт быстрой проверки опроса сервера без Discord
├── requirements.txt      # Зафиксированные зависимости проекта
├── .env.example          # Шаблон конфигурации
└── .gitignore            # Исключения для Git (.env, .venv, логи и кэш)
```

---

## 🚀 Установка и запуск

Требуется **Python 3.11+** (рекомендуется `3.12` или `3.13`).

### 1. Настройка прав в Discord Developer Portal

Перед запуском настройте бота в [Discord Developer Portal](https://discord.com/developers/applications):
- Вкладка **Bot → Privileged Gateway Intents**: включите `Server Members Intent` и `Message Content Intent`.
- Вкладка **OAuth2 → URL Generator**:
  - **Scopes**: `bot`, `applications.commands`
  - **Bot Permissions**: `Send Messages`, `Embed Links`, `Attach Files`, `Read Message History`, `View Audit Log`, `Manage Roles`
- Если используете выдачу роли по кнопке (`RULES_ROLE_ID`), перетащите роль бота в списке ролей сервера **выше** выдаваемой роли.

### 2. Конфигурация `.env`

Основные переменные в `.env` (шаблон — [.env.example](.env.example)):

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
VK_TOKEN=
VK_DOMAIN=rpwayzer
VK_CHANNEL_ID=
VK_PING_EVERYONE=true
VK_POLL_INTERVAL=60
GUILD_ID=
EXTRA_GUILD_IDS=
PROMO_ALLOWED_USER_IDS=
COMMANDS_CHANNEL_ID=
ENABLE_STATS=false
```

- `LIVE_STATUS_CHANNEL_ID` — ID канала для компактного автообновляемого лайв-статуса раз в 5 минут.
- `LOG_CHANNEL_ID` — ID канала логов (нужны права на чтение канала, отправку, embed и `View Audit Log`).
- `RULES_CHANNEL_ID` и `RULES_ROLE_ID` — ID канала для кнопки правил и ID выдаваемой роли (нужны `Manage Roles` и позиция роли бота выше целевой роли).
- `VK_TOKEN`, `VK_DOMAIN`, `VK_CHANNEL_ID` — сервисный ключ VK, домен группы (`rpwayzer`) и ID канала для публикации новых постов (при `VK_PING_EVERYONE=true` добавляет `@everyone`, требуются права `Mention Everyone`).
- `GUILD_ID` — ID основного Discord-сервера; `EXTRA_GUILD_IDS` — дополнительные серверы (через запятую) для синхронизации slash-команд.
- `PROMO_ALLOWED_USER_IDS` — ID пользователей через запятую, которым разрешено использовать `/promo` (видимость в меню `/` дополнительно настраивается в *Настройки сервера → Интеграции → бот → `/promo`*).
- `COMMANDS_CHANNEL_ID` — ID канала (например, `#🤖┃бот`), в котором на основном сервере `GUILD_ID` разрешены команды `/online` и `/players`.

---

### 🪟 Запуск на Windows (PowerShell)

```powershell
git clone https://github.com/Rayz1337/gmod-status-bot.git
cd gmod-status-bot

python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
# Заполните .env

# Проверка ответа игрового сервера (без Discord)
.\.venv\Scripts\python.exe check_server.py

# Запуск бота
.\.venv\Scripts\python.exe -u bot.py
```

---

### 🐧 Деплой на Ubuntu / Debian (24/7 VPS)

#### Шаг 1. Подготовка окружения

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip

git clone https://github.com/Rayz1337/gmod-status-bot.git /root/gmod-status-bot
cd /root/gmod-status-bot

python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

cp .env.example .env
nano .env   # вставьте токен и ID каналов
```

Проверить опрос GMod-сервера перед запуском:

```bash
.venv/bin/python check_server.py
```

#### Вариант A. Запуск и автозапуск через PM2

Подходит, если на сервере уже установлен Node.js и `pm2` (или установите через `npm i -g pm2`):

```bash
cd /root/gmod-status-bot
pm2 start .venv/bin/python --name gmod-status-bot -- -u bot.py
pm2 save
pm2 startup   # выполните команду, которую выведет pm2, для автозапуска после перезагрузки
```

Полезные команды PM2:

```bash
pm2 status
pm2 logs gmod-status-bot --lines 50
pm2 restart gmod-status-bot
pm2 stop gmod-status-bot
```

#### Вариант B. Запуск через `systemd` (без Node.js)

Создайте unit-файл `/etc/systemd/system/gmod-status-bot.service`:

```ini
[Unit]
Description=WayZer GMod Status Discord Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/root/gmod-status-bot
ExecStart=/root/gmod-status-bot/.venv/bin/python -u /root/gmod-status-bot/bot.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

Включите и запустите сервис:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now gmod-status-bot
sudo systemctl status gmod-status-bot
```

Просмотр логов `systemd`:

```bash
journalctl -u gmod-status-bot -f
```

#### Обновление бота на Ubuntu

```bash
cd /root/gmod-status-bot
git pull --ff-only origin main
.venv/bin/pip install -r requirements.txt

# В зависимости от того, чем запущен бот:
pm2 restart gmod-status-bot
# или: sudo systemctl restart gmod-status-bot
```

---

### 🍎 Запуск на macOS

```bash
git clone https://github.com/Rayz1337/gmod-status-bot.git
cd gmod-status-bot

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# Заполните .env

.venv/bin/python -u bot.py
```

---

## 🧪 Тестирование

Windows:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Linux / macOS:

```bash
.venv/bin/python -m pytest -v
```
