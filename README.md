# Discord Group Chat Summarizer & Music Self-Bot

This project is a Discord self-bot (running as a personal user account) for private group chats (Group Chat / Group DM). It is built from independent, auto-loaded **features**: chat summaries with Gemini, YouTube music in voice calls, automatic TikTok / Facebook Reel downloads, daily luck with AI pixel art, a gacha battle game, Tarot, I Ching, and more. See [Features](#-features) below.

---

## ⚠️ Important Notice (Discord ToS)

> [!WARNING]
> Using a **Self-bot** (automating a personal account) violates Discord's **Terms of Service (ToS)**.
> The account running this bot may be detected and permanently banned by Discord.
> Use **only a clone/test account** for this project, and never use your main account.

---

## 🛠️ System Requirements

Before getting started, make sure your machine has:
1. **Python 3.11** or newer.
2. **uv** (a fast Python package manager). Install with:
   ```bash
   pip install uv
   ```
3. **FFmpeg** (audio processing and decoding tool).
   - **Ubuntu/Debian:** `sudo apt update && sudo apt install -y ffmpeg`
   - **macOS (Homebrew):** `brew install ffmpeg`
   - **Windows:** Download from the FFmpeg website and add the `bin` folder to your PATH.

---

## ⚙️ Configuration and Installation

### 1. Prepare the `.env` file
Copy or create a `.env` file in the project root:
```env
DISCORD_TOKEN=your_discord_user_token_here
GEMINI_API_KEY=your_gemini_api_key_here
# CHANNEL_ID=your_target_channel_id_here  # (Optional)
```

> [!IMPORTANT]
> **How to get your Discord User Token (Self-bot Token):**
> 1. Open Discord in a web browser (Chrome/Firefox) and sign in with your test account.
> 2. Press `F12` (or `Ctrl + Shift + I`) to open Developer Tools, then select the **Network** tab.
> 3. Send a message or switch channels to generate requests.
> 4. Find a request with names starting with `messages` or `science`.
> 5. In the **Request Headers**, copy the value of the **`Authorization`** field (this is your user token, a long string not prefixed with `Bot `).
> 6. Paste this value into `DISCORD_TOKEN` in `.env`.

> [!TIP]
> **Turn features off (Optional):** set `DISABLED_FEATURES=gacha,music` (feature folder names, comma-separated).

> [!TIP]
> **How to filter commands by CHANNEL_ID (Optional):**
> If you want the bot to only respond in a specific Group DM or chat channel, add `CHANNEL_ID=YOUR_CHANNEL_ID` to `.env`. If not set, the bot will respond to commands from any chat it is in.

### 2. Install dependencies
Use `uv` to install all dependencies from `requirements.txt`:
```bash
uv pip install -r requirements.txt
```

### Development checks

Install the development dependencies and Git hooks once:

```bash
uv sync --group dev
uv run pre-commit install
```

The hooks enforce two stages:

- `git commit`: run Ruff and the non-AI tests.
- `git push`: run the real Gemini integration tests. A valid `GEMINI_API_KEY`
  must exist in the local `.env`; a missing/invalid key or failed AI feature blocks
  the push. These tests make real API calls and may consume Gemini quota.

Run the same checks manually:

```bash
uv run ruff check .
uv run pytest
uv run pytest tests/ai -m ai
uv run pre-commit run --all-files
uv run pre-commit run --hook-stage pre-push --all-files
```

`uv run pytest` skips the `ai` tests by default. GitHub Actions only runs Ruff and
those tests, so CI never needs or exposes the Gemini API key.

---

## 🚀 Run the Bot

### Run locally

Start the application with:
```bash
uv run python -m app.main
```

The bot will automatically load environment variables from `.env` and log in with your user account.

---

## 🐳 Deploy with Docker

> [!TIP]
> Docker is recommended for running the bot continuously on a server/VPS without installing Python or FFmpeg manually.

### Requirements

- **Docker** installed ([installation guide](https://docs.docker.com/get-docker/))

### 1. Prepare the `.env` file

Create a `.env` file in the project root (see the instructions above):
```env
DISCORD_TOKEN=your_discord_user_token_here
GEMINI_API_KEY=your_gemini_api_key_here
```

> [!CAUTION]
> Never commit your `.env` file to Git. `.gitignore` is configured to ignore it.

### 2. Build the image

```bash
docker build -t discord-summarizer-bot .
```

### 3. Run the container

```bash
docker run -d \
  --name discord-bot \
  --env-file .env \
  --restart unless-stopped \
  discord-summarizer-bot
```

| Flag | Meaning |
|---|---|
| `-d` | Run detached |
| `--name discord-bot` | Set a container name for easier management |
| `--env-file .env` | Load environment variables from `.env` |
| `--restart unless-stopped` | Restart automatically if the bot crashes, unless stopped manually |

### 4. Manage the container

```bash
# View logs in real time
docker logs -f discord-bot

# View the last 50 log lines
docker logs discord-bot --tail 50

# Stop the bot
docker stop discord-bot

# Restart the bot
docker restart discord-bot

# Remove the container (must stop first)
docker rm discord-bot
```

### 5. Update the bot (after code changes)

```bash
# Rebuild the image with updated code
docker build -t discord-summarizer-bot .

# Remove the old container and run again
docker rm -f discord-bot
docker run -d \
  --name discord-bot \
  --env-file .env \
  -e TZ=Asia/Ho_Chi_Minh \
  --restart unless-stopped \
  discord-summarizer-bot
```

---

## 🧩 Features

Every folder in [`app/features/`](app/features) is a feature that the bot loads automatically.
Type `.help` in Discord for the live command list (it is generated from the loaded features).

| Feature | What it does |
|---|---|
| [`media`](app/features/media) | Auto-download TikTok videos/slideshows and Facebook Reels posted in the chat |
| [`summarize`](app/features/summarize) | `.tomtat`, `.tomtat_time`, `.cau_hoi` – Gemini chat summaries and drama questions |
| [`luck`](app/features/luck) | `.get_luck`, `.get_luck_v2` – daily luck, v2 with a locally generated pixel-art sprite |
| [`gacha`](app/features/gacha) | `.gacha`, `.sd`, `.tui_do`, `.bxh` – daily item gacha with battles and a leaderboard |
| [`taixiu`](app/features/taixiu) | `.taixiu` – 3-dice Tài Xỉu |
| [`xinkeo`](app/features/xinkeo) | `.xinkeo` – traditional divination sticks with a Gemini reading |
| [`tarot`](app/features/tarot) | `.tarot` – 4-card Tarot spread with a Gemini reading |
| [`kinhdich`](app/features/kinhdich) | `.rutque`, `.luachon`, `.thongke_kinhdich` – I Ching readings |
| [`danh_hieu`](app/features/danh_hieu) | `.danh_hieu` – daily funny titles for the group from the last 24h of chat |
| [`music`](app/features/music) | `.play`, `.next`, `.queue`, `.join`, `.leave` – YouTube audio in voice calls |

Each feature folder has its own `README.md` with commands, configuration, and stored data.

## 🤝 Contributing

New features are welcome! Copy [`app/features/_template`](app/features/_template), and read
[CONTRIBUTING.md](CONTRIBUTING.md) (Vietnamese) for the structure, conventions, and checks.
