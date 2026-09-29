# BU InfoBot

An information chatbot for Bahria University (BU). It answers public questions (fees, dates,
programmes, contacts, policies) from data collected from the public websites
`www.bahria.edu.pk` and `int.bahria.edu.pk`. The full design is in
[docs/bahria-chatbot-complete-guide-v1.1.md](docs/bahria-chatbot-complete-guide-v1.1.md).

## What is built

Only the **data collection pipeline** (guide Part A): find every page and file on the BU
website, download it politely, extract it, classify it, parse it into facts and store the results.
There are no AI (LLM) calls in this part. Chunking, embeddings, publishing, quarantine and
scheduled lanes are not part of the current scope.

| Folder | What it holds |
|---|---|
| [backend/](backend/) | Python: the data collection pipeline, storage and tests. How to run every command: [backend/README.md](backend/README.md). |
| [frontend/](frontend/) | The chat widget and the admin console, later. No code yet. |
| [docs/](docs/) | The design guide. |

## Quick start (Windows)

```powershell
copy .env.example .env               # fill in BU_BOT_CONTACT and the passwords
docker compose up -d                 # PostgreSQL 16, Redis, MinIO (see docker-compose.yml)
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m pytest
.venv\Scripts\python -m data_collection crawl --max-pages 200
```

Every command is described in [backend/README.md](backend/README.md).
