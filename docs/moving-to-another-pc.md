# Moving the BU InfoBot project to another PC or laptop

Written for: the project owner, doing the move by hand, one command at a time.

**What you are moving**

| Part | Where it lives now | How it travels |
|---|---|---|
| Code, docs, tests, golden dataset, eval results | the project folder | **GitHub** (already pushed) |
| Passwords and API keys | `.env` (project root) | **copy the file** (never GitHub) |
| Database: pages, facts, chunks, embeddings | Docker volume `bukcchatbot_postgres-data` | **dump file** `bu_infobot-2026-10-22.dump` (79 MB) |
| Raw downloaded files (HTML, PDFs) | Docker volume `bukcchatbot_minio-data` | **tar file** `minio-data-2026-10-22.tar.gz` (1.6 GB) |
| Crawl queue | Docker volume `bukcchatbot_redis-data` | not needed (`crawl --resume` rebuilds it from the database) |
| Reports, exports, logs | `backend\reports`, `exports`, `logs` | not needed (regenerated), copy only if you want the history |

The two backup files are checked: the dump was test-restored and its counts matched the live database (2,964 pages, 4,511 page versions, 13,035 chunks, all embedded); the tar holds every real file of the live MinIO volume.

Commands are PowerShell. Run them from the folder named in each step.

---

## PART 1: on the OLD PC (this one)

### 1.1 Make sure the code is pushed

```powershell
cd "C:\Users\staff\Documents\BUKC Chatbot"
git status
git log origin/main..HEAD --oneline
```

`git status` must say "nothing to commit" and the second command must print nothing. If not, `git add -A`, `git commit -m "..."`, `git push`. (`.env` and `backend\backups\` are ignored on purpose.)

### 1.2 Make fresh backups (only if the data changed since 2026-10-22)

Skip this step if you have not crawled, chunked or embedded since. Docker must be running.

```powershell
cd "C:\Users\staff\Documents\BUKC Chatbot"

# the database (replace the date in the file name)
docker compose exec -T postgres pg_dump -U postgres -Fc bu_infobot > backend\backups\bu_infobot-NEWDATE.dump
```

`postgres` and `bu_infobot` are `POSTGRES_ADMIN_USER` and `POSTGRES_DB` from your `.env`.

The `>` in Windows PowerShell 5.1 can damage a binary file. If you are not sure which PowerShell you have, make the dump inside the container instead:

```powershell
docker compose exec -T postgres sh -c "pg_dump -U postgres -Fc bu_infobot -f /tmp/backup.dump"
docker compose cp postgres:/tmp/backup.dump backend\backups\bu_infobot-NEWDATE.dump
```

The raw files:

```powershell
docker run --rm -v bukcchatbot_minio-data:/data -v "${PWD}\backend\backups:/backup" alpine tar czf /backup/minio-data-NEWDATE.tar.gz -C /data .
```

### 1.3 Note the file sizes and fingerprints

You will compare these on the new PC to be sure nothing broke on the way.

```powershell
Get-FileHash backend\backups\bu_infobot-2026-10-22.dump -Algorithm SHA256
Get-FileHash backend\backups\minio-data-2026-10-22.tar.gz -Algorithm SHA256
```

Write the two long hash values down (or save the output to a text file).

### 1.4 Collect what to carry

Copy these to a USB drive, an external disk, or a private cloud folder:

1. `C:\Users\staff\Documents\BUKC Chatbot\.env`
2. `C:\Users\staff\Documents\BUKC Chatbot\backend\backups\bu_infobot-2026-10-22.dump`
3. `C:\Users\staff\Documents\BUKC Chatbot\backend\backups\minio-data-2026-10-22.tar.gz`
4. Optional: the Claude memory folder `C:\Users\staff\.claude\projects\c--Users-staff-Documents-BUKC-Chatbot\memory\`
5. Optional: `backend\reports`, `backend\exports`, `backend\logs`, `backend\quality-test-output`

`.env` holds your passwords and API keys. Do not email it, do not put it on GitHub, and do not leave it in a shared folder.

Total about 1.7 GB, so a USB stick or external disk is easiest.

### 1.5 Do not delete anything on the old PC yet

Keep the old PC's Docker volumes until the new PC is fully checked (Part 3).

---

## PART 2: on the NEW PC or laptop

### 2.1 Install the programs

Open PowerShell as a normal user:

```powershell
winget install Git.Git
winget install Docker.DockerDesktop
winget install Python.Python.3.12
```

Restart the computer after Docker Desktop installs, open Docker Desktop once, and wait until it says "Engine running". If Docker asks to enable WSL 2, say yes.

Optional (the code skips these if missing and reports "not tested"):

```powershell
winget install UB-Mannheim.TesseractOCR      # OCR for images and scanned PDFs
```

Check:

```powershell
git --version
docker --version
py -3.12 --version
```

### 2.2 Get the code

**Important:** clone into a folder named exactly `BUKC Chatbot`. Docker names its volumes after the folder name (`bukcchatbot_postgres-data` and so on), and the restore commands below use those names.

```powershell
cd $HOME\Documents
git clone https://github.com/Inaamallah/Bahria-Chatbot.git "BUKC Chatbot"
cd "BUKC Chatbot"
git log --oneline -3
```

If you clone it into a differently named folder, run `docker volume ls` after step 2.4 and use the real volume names everywhere below.

### 2.3 Put the copied files in place

```powershell
# adjust E:\ to your USB drive letter
copy E:\transfer\.env "$HOME\Documents\BUKC Chatbot\.env"
mkdir "$HOME\Documents\BUKC Chatbot\backend\backups" -Force
copy E:\transfer\bu_infobot-2026-10-22.dump "$HOME\Documents\BUKC Chatbot\backend\backups\"
copy E:\transfer\minio-data-2026-10-22.tar.gz "$HOME\Documents\BUKC Chatbot\backend\backups\"
```

Check the files arrived whole. Both hashes must equal the ones you wrote down in step 1.3:

```powershell
cd "$HOME\Documents\BUKC Chatbot"
Get-FileHash backend\backups\bu_infobot-2026-10-22.dump -Algorithm SHA256
Get-FileHash backend\backups\minio-data-2026-10-22.tar.gz -Algorithm SHA256
```

If a hash differs, copy the file again.

The `.env` file keeps the same passwords, ports and names as on the old PC. Leave them as they are. If port 5433 (`POSTGRES_PORT`) is already used on the laptop, change only that number in `.env`, before the next step.

### 2.4 Start PostgreSQL, Redis and MinIO (empty)

```powershell
cd "$HOME\Documents\BUKC Chatbot"
docker compose up -d
docker compose ps
```

Wait until `postgres` and `redis` say `healthy` (about 30 seconds). On the first start, Docker automatically:
- creates the database `bu_infobot`,
- creates the `data_collection` login (using the password from `.env`),
- installs the pgvector extension.

You now have empty stores. Next you fill them.

### 2.5 Restore the database (this is how the data gets into PostgreSQL)

First copy the dump into the PostgreSQL container, then restore from inside it. This avoids problems with PowerShell and binary files.

```powershell
docker compose cp backend\backups\bu_infobot-2026-10-22.dump postgres:/tmp/restore.dump
docker compose exec postgres pg_restore -U postgres -d bu_infobot --clean --if-exists /tmp/restore.dump
```

Use your `.env` values if they differ: `postgres` is `POSTGRES_ADMIN_USER`, `bu_infobot` is `POSTGRES_DB`.

Messages like `extension "vector" does not exist, skipping` or `table "..." does not exist, skipping` are normal on an empty database. Real errors say `ERROR:` and the command ends with "errors ignored on restore: N". If you see errors you do not understand, stop and ask before going on.

Do **not** add `--no-owner`. The tables must be owned by the `data_collection` login, which the pipeline uses.

Check it:

```powershell
docker compose exec postgres psql -U postgres -d bu_infobot -c "select count(*) as pages from page; select count(*) as chunks, count(embedding) as embedded from chunk; select version_num from alembic_version;"
```

Expected: pages 2964, chunks 13035, embedded 13035, version 0003 (or newer if you migrated later).

Clean up the copy inside the container:

```powershell
docker compose exec postgres rm /tmp/restore.dump
```

### 2.6 Restore the raw files into MinIO

MinIO must be stopped while its volume is filled.

```powershell
docker compose stop minio
docker run --rm -v bukcchatbot_minio-data:/data -v "${PWD}\backend\backups:/backup" alpine tar xzf /backup/minio-data-2026-10-22.tar.gz -C /data
docker compose start minio
```

If you get `no such volume`, the volume has another name. Run `docker volume ls`, find the one ending in `minio-data`, and use that name instead of `bukcchatbot_minio-data`.

Check the count (about 7,574 real files, plus MinIO internal files):

```powershell
docker run --rm -v bukcchatbot_minio-data:/data alpine sh -c "find /data -type f -not -path '/data/.minio.sys/*' | wc -l"
```

### 2.7 Set up Python

```powershell
cd "$HOME\Documents\BUKC Chatbot\backend"
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
```

For `embed`, `ask` and `--embed` you also need the embedding libraries (large download, torch):

```powershell
.venv\Scripts\python -m pip install -r requirements-embeddings.txt
```

For the evaluation scripts only:

```powershell
.venv\Scripts\python -m pip install -r requirements-eval.txt
```

For pages that need JavaScript (the crawl uses this):

```powershell
.venv\Scripts\python -m playwright install chromium
```

---

## PART 3: check that the new PC works

Run all of these from `backend\`.

```powershell
cd "$HOME\Documents\BUKC Chatbot\backend"

# 1. tables are at the newest version (should print nothing new / no migration run)
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m alembic current

# 2. tests (offline, no Docker needed)
.venv\Scripts\python -m pytest

# 3. the chunk table is healthy
.venv\Scripts\python -m ingestion chunk --check

# 4. all chunks have embeddings
.venv\Scripts\python -m ingestion embed --status

# 5. crawl state
.venv\Scripts\python -m ingestion crawl-status

# 6. a real search (first run downloads the bge-m3 model, about 2 GB; --no-ai needs no API key)
.venv\Scripts\python -m ingestion ask "what is the fee of BS CS at Karachi?" --no-ai
```

You are done when:
- `alembic current` shows `0003`,
- `pytest` passes,
- `embed --status` shows 13,035 of 13,035 embedded,
- `ask` prints chunks from Bahria University pages.

Only now is it safe to remove the old PC's data, and only if you want to.

---

## PART 4: carry on working

- Open the project folder in VS Code and start Claude Code there.
- To bring my notes along, copy the saved memory folder to the same place on the new PC: `C:\Users\<new-user>\.claude\projects\c--Users-<new-user>-Documents-BUKC-Chatbot\memory\`. The folder name is built from the project path, so it changes when the user name or location changes. Copy the files into whatever folder Claude Code creates for the new project path.
- Claude Code needs to be logged in again on the new PC (the `--judge claude` evaluation uses that login).
- `.env` already has `GEMINI_API_KEY` and `GROQ_API_KEY`, so `ask` and the evaluation scripts work as before.

---

## If something goes wrong

| Problem | What to do |
|---|---|
| `docker compose up -d` fails | Docker Desktop is not running yet. Start it and wait for "Engine running". |
| Port already in use | Change `POSTGRES_PORT` (or the Redis / MinIO port) in `.env`, then `docker compose up -d` again. |
| Hash of a file differs | The copy is damaged. Copy it again. |
| `pg_restore` says `role "data_collection" does not exist` | The volume was not empty on first start, so the first-start script did not run. Run `docker compose down -v` (this deletes the **new, empty** volumes only), then `docker compose up -d`, then redo step 2.5. |
| `pg_restore` says `type "vector" does not exist` | The pgvector image or the first-start script was not used. Check `docker-compose.yml` uses `pgvector/pgvector:pg16-trixie`, then do the same reset as the line above. |
| `alembic` says it cannot log in | `.env` passwords differ from the ones the database was created with. Use the same `.env` as the old PC, then reset the empty volumes as above. |
| MinIO restore: `no such volume` | `docker volume ls`, use the real volume name. |
| `ask` finds nothing | Run `embed --status`; if it is not 13,035 of 13,035, run `embed` (it continues where it stopped). |
| The numbers after restore are lower than expected | You restored an older dump. Check the file name and date; make a new dump on the old PC (step 1.2). |

`docker compose down -v` deletes the volumes of the project. Use it only on the new PC, before you have restored anything, and never on the old PC.

---

## Quick copy-paste summary

Old PC: push the code, then carry `.env`, the `.dump` file and the `.tar.gz` file.

New PC:

```powershell
cd $HOME\Documents
git clone https://github.com/Inaamallah/Bahria-Chatbot.git "BUKC Chatbot"
cd "BUKC Chatbot"
# put .env in this folder and the two backup files in backend\backups\
docker compose up -d
docker compose cp backend\backups\bu_infobot-2026-10-22.dump postgres:/tmp/restore.dump
docker compose exec postgres pg_restore -U postgres -d bu_infobot --clean --if-exists /tmp/restore.dump
docker compose stop minio
docker run --rm -v bukcchatbot_minio-data:/data -v "${PWD}\backend\backups:/backup" alpine tar xzf /backup/minio-data-2026-10-22.tar.gz -C /data
docker compose start minio
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-embeddings.txt
.venv\Scripts\python -m alembic current
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ingestion embed --status
```
