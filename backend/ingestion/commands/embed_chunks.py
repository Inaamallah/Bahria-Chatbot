"""Embed the stored chunks with bge-m3 (A7, guide §6.10) and save the numbers on the chunk table.

Works on the chunk table only; it downloads no page and changes no text. It embeds the chunks that
have no embedding from the current model yet, saves every 32 chunks, and can be stopped (Ctrl+C)
and started again at any time: it continues where it stopped. After `chunk` has changed some
pages, run it again and only the changed chunks are embedded. The model runs on this machine
(CPU): the first run of all chunks takes hours.

    python -m ingestion embed                 every chunk that still needs it
    python -m ingestion embed --limit 50      only 50 chunks (to time it)
    python -m ingestion embed --status        how many are done; embeds nothing
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Optional


def _duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    return f"{minutes // 60} h {minutes % 60:02d} min" if minutes >= 60 else f"{minutes} min {int(seconds % 60):02d} s"


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="python -m ingestion embed")
    ap.add_argument("--limit", type=int, help="embed at most this many chunks")
    ap.add_argument("--status", action="store_true", help="only show how many chunks are embedded")
    args = ap.parse_args(argv)
    os.environ.setdefault("TQDM_DISABLE", "1")      # the model library's progress bars would flood the log
    from database.storage.connection_settings import load_env_file
    load_env_file()
    from database.storage.postgres_database import PostgresDatabase
    from ingestion import settings
    from ingestion.embed import embedder as embeddings

    db = PostgresDatabase()
    counts = db.embedding_counts(settings.EMBED_MODEL)
    print(f"{counts['done']:,} of {counts['chunks']:,} chunks are embedded with {settings.EMBED_MODEL}")
    if args.status:
        return 0
    todo = db.chunks_to_embed(settings.EMBED_MODEL, args.limit)
    if not todo:
        print("Nothing to embed.")
        return 0
    try:
        embeddings.load_model()
    except ImportError:
        print("not run: FlagEmbedding is missing (pip install -r requirements-embeddings.txt)")
        return 1

    print(f"embedding {len(todo):,} chunk(s), shortest first; stop any time with Ctrl+C and run again to continue")
    started = last_report = time.monotonic()
    done = cut = letters_done = 0
    letters = sum(len(c["text"]) for c in todo)        # time goes with the length of the text, not the number of chunks
    try:
        for i in range(0, len(todo), settings.EMBED_SAVE_EVERY):
            batch = todo[i:i + settings.EMBED_SAVE_EVERY]
            cut += sum(1 for c in batch if embeddings.token_count(c["text"]) > settings.EMBED_MAX_TOKENS)
            vectors = embeddings.encode([c["text"] for c in batch])
            db.save_embeddings(settings.EMBED_MODEL, [
                (c["id"], embeddings.as_vector(dense), embeddings.as_sparse_vector(weights))
                for c, (dense, weights) in zip(batch, vectors)])
            done += len(batch)
            letters_done += sum(len(c["text"]) for c in batch)
            now = time.monotonic()
            if now - last_report >= 60 or done == len(todo):
                last_report = now
                left = (letters - letters_done) * (now - started) / letters_done
                print(f"  {done:,} of {len(todo):,} done ({100 * letters_done / letters:.1f}% of the text) after "
                      f"{_duration(now - started)}; about {_duration(left)} more" if done < len(todo)
                      else f"  {done:,} of {len(todo):,} done in {_duration(now - started)}")
    except KeyboardInterrupt:
        print(f"stopped after {done:,} chunk(s); they are saved. Run the command again to continue.")
    if cut:
        print(f"{cut:,} chunk(s) were longer than {settings.EMBED_MAX_TOKENS:,} word pieces: their end was not read")
    counts = db.embedding_counts(settings.EMBED_MODEL)
    print(f"{counts['done']:,} of {counts['chunks']:,} chunks are embedded with {settings.EMBED_MODEL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
