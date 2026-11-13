"""Start the chat API:  .venv\\Scripts\\python -m chat_api [--host 127.0.0.1] [--port 8000] [--reload]"""
from __future__ import annotations

import argparse

import uvicorn

from ingestion import settings
from ingestion.system_tools import add_tool_folders_to_path


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m chat_api", description="Run the BU InfoBot chat API.")
    ap.add_argument("--host", default=settings.CHAT_API_HOST)
    ap.add_argument("--port", type=int, default=settings.CHAT_API_PORT)
    ap.add_argument("--reload", action="store_true", help="restart when the code changes (development)")
    args = ap.parse_args()
    add_tool_folders_to_path()
    print(f"BU InfoBot API on http://{args.host}:{args.port}  (bge-m3 loads in the background; "
          "/api/health says when it is ready)")
    uvicorn.run("chat_api.server:app", host=args.host, port=args.port, reload=args.reload, workers=1)


if __name__ == "__main__":
    main()
