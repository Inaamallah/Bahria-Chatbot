"""Make the optional system tools findable when a command runs without an activated venv.

Tesseract installs to C:\\Program Files\\Tesseract-OCR without touching PATH, and ocrmypdf lives in
the venv's Scripts folder. Adding both folders to PATH (for this process only) lets the PDF path
find them. Tools that are still missing are reported as "not tested", never as failures.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

CANDIDATE_FOLDERS = [
    Path(sys.executable).parent,                          # venv Scripts: ocrmypdf.exe
    Path(r"C:\Program Files\Tesseract-OCR"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR"),
]


def add_tool_folders_to_path() -> None:
    parts = os.environ.get("PATH", "").split(os.pathsep)
    for folder in CANDIDATE_FOLDERS:
        if folder.is_dir() and str(folder) not in parts:
            parts.append(str(folder))
    gs = sorted(Path(r"C:\Program Files\gs").glob("gs*/bin")) if Path(r"C:\Program Files\gs").is_dir() else []
    if gs and str(gs[-1]) not in parts:
        parts.append(str(gs[-1]))
    os.environ["PATH"] = os.pathsep.join(parts)


def tool_report() -> dict[str, str]:
    return {name: shutil.which(exe) or "missing" for name, exe in
            (("tesseract", "tesseract"), ("ocrmypdf", "ocrmypdf"), ("ghostscript", "gswin64c"))}
