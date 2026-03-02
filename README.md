# Multi-Agent Discord Bot (A2A)

Menjalankan beberapa Discord bot secara bersamaan, masing-masing terhubung ke A2A agent endpoint yang berbeda. Dikembangkan dari [agentbuilder-a2a-discord](../agentbuilder-a2a-discord).

## Cara Kerja

Setiap entry di `agents.json` = satu Discord bot terpisah. Semua bot berjalan **concurrent** dalam satu proses Python menggunakan `asyncio.gather`. Jika satu bot gagal, bot lainnya tetap berjalan.

```
agents.json
  ├── agent-imigrasi  →  Discord Bot 1  →  A2A Endpoint 1
  └── agent-pajak     →  Discord Bot 2  →  A2A Endpoint 2
```

## Persiapan di Discord Developer Portal

Untuk setiap agent, buat Discord Application terpisah:

1. Buka https://discord.com/developers/applications
2. Klik **New Application** → beri nama (misal `Agent Imigrasi`)
3. Masuk ke tab **Bot** → klik **Add Bot**
4. Aktifkan **Message Content Intent** di Privileged Gateway Intents
5. Copy **Token** → isi ke `discord_token` di `agents.json`
6. Invite bot ke server via OAuth2 URL Generator (scope: `bot`, permission: `Send Messages`, `Read Messages/View Channels`)

Ulangi untuk setiap agent.

## Setup

```bash
# 1. Clone / masuk ke direktori
cd agentbuilder-a2a-discord-multi

# 2. Salin template konfigurasi
cp agents.example.json agents.json

# 3. Edit agents.json — isi token, URL, dan API key per agent

# 4. Install dependencies
pip install .
# atau dengan uv:
uv sync
```

## Konfigurasi (agents.json)

```json
{
  "global": {
    "mention_only": true,
    "channel_only": []
  },
  "agents": [
    {
      "name": "agent-imigrasi",
      "discord_token": "TOKEN_BOT_1",
      "agent_url": "https://your-kibana.io/api/agent_builder/a2a/agent-imigrasi",
      "api_key": "API_KEY_1",
      "mention_only": null,
      "channel_only": null
    }
  ]
}
```

### Field Konfigurasi

| Field | Lokasi | Wajib | Deskripsi |
|---|---|---|---|
| `mention_only` | global / per-agent | Tidak | Bot hanya respons jika di-mention. Default: `false` |
| `channel_only` | global / per-agent | Tidak | List channel ID. Kosong = semua channel. Default: `[]` |
| `name` | per-agent | Ya | Nama identifikasi (untuk logging) |
| `discord_token` | per-agent | Ya | Token Discord bot |
| `agent_url` | per-agent | Ya | URL endpoint A2A agent |
| `api_key` | per-agent | Tidak | API key untuk autentikasi (`null` jika tidak diperlukan) |

**Prioritas:** per-agent (jika tidak `null`) → global → default

## Menjalankan

```bash
python main.py
# atau
uv run main.py
```

Output log:
```
2024-01-01 [main] INFO: Found 2 agent(s) to start.
2024-01-01 [bot.agent-imigrasi] INFO: Bot logged in as Agent Imigrasi#1234
2024-01-01 [bot.agent-pajak] INFO: Bot logged in as Agent Pajak#5678
```

## Perintah di Discord

| Perintah | Fungsi |
|---|---|
| Mention bot + pesan | Kirim pesan ke agent |
| `!reset` / `!clear` / `!new` | Hapus konteks sesi di channel tersebut |

## Docker

```bash
# Build
docker build -t a2a-discord-multi .

# Run (mount agents.json ke container)
docker run -v $(pwd)/agents.json:/app/agents.json a2a-discord-multi
```

## Fitur

- **Multi-bot concurrent** — semua bot berjalan dalam satu proses
- **Isolasi sesi** — setiap bot punya session memory sendiri per channel
- **Isolasi error** — satu bot crash tidak mematikan bot lain
- **Poll support** — agent dapat mengirim `<poll>Q|Opt1|Opt2</poll>` yang dirender sebagai Discord native poll
- **Long message** — respons > 2000 karakter otomatis dipecah
