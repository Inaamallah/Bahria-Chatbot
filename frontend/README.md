# Frontend: the BU InfoBot chat

A React (Vite) chat page for students. It sends each question to the backend's chat API
(`backend/chat_api/`), which runs the RAG pipeline (`backend/ingestion/rag_pipeline.py`) and returns a checked
reply with numbered sources. Citations such as `[S1]` in the reply become small links to the page they came from,
and every reply lists its sources (the cited ones marked in gold, with the text the answer used).

Colours come from the Bahria University logo (navy `#2d398d`, deep navy `#111a77`, sky blue `#c4e3f5`) and
from bahria.edu.pk's stylesheet (ink navy `#0a1c44`, gold `#bb9e5a`, light gold `#e2cba2`); the font is
Poppins, the same as the university site. Light and dark mode follow the system setting.

## Run it (development)

Needs Node.js 20 or newer (installed: 26.13 LTS) and the backend ready (Docker up, chunks embedded, keys in `.env`).

```powershell
# 1. the API, in one terminal (from backend/)
cd backend
.venv\Scripts\python -m pip install -r requirements-api.txt     # once
.venv\Scripts\python -m chat_api                                 # http://127.0.0.1:8000

# 2. the frontend, in a second terminal
cd frontend
npm install                                                      # once
npm run dev                                                      # http://localhost:5173
```

Vite passes every `/api/...` request to port 8000 (`vite.config.js`), so nothing else needs setting up.
The status badge in the header shows whether the API, the database and the models are ready.

## One process (production-like)

```powershell
cd frontend; npm run build          # writes frontend/dist/
cd ..\backend; .venv\Scripts\python -m chat_api
```

When `frontend/dist/` exists the API serves the page itself on http://127.0.0.1:8000.

## Files

- `src/App.jsx`: the conversation (kept in the browser's localStorage), the campus choice, and health polling
- `src/api.js`: the three calls: `GET /api/health`, `GET /api/campuses`, `POST /api/chat`
- `src/components/`: `Header`, `WelcomeScreen` (example questions), `ChatMessage`, `MessageText` (citations,
  links, lists), `SourceList`, `Composer`
- `src/styles.css`: the colours as CSS variables at the top

## The API the page calls

`POST /api/chat` with `{"question": "...", "campus": "KHI" | null, "history": [{"role": "user"|"assistant", "text": "..."}]}`
returns `{"reply": {"text", "found_answer", "fallback", "model", "sources": [{"number", "title", "url", "campus",
"cited", "preview"}]}, "campus", "understood", "notes", "seconds"}`. Only the last 6 messages of the history are used
(`settings.CHAT_API_HISTORY_MESSAGES`), so follow-ups like "and its duration?" work.
