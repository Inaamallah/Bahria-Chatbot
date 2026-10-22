"""A3 image path (guide §5.2): quick "any real words?" check, then Tesseract OCR."""
from __future__ import annotations

import io
import os
import re
import shutil
from dataclasses import dataclass, field
from typing import Optional

from ingestion import settings

WIN_TESSERACT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
INSTALL_HINT = "winget install UB-Mannheim.TesseractOCR  (then reopen the terminal)"
REAL_WORD_RE = re.compile(r"^[A-Za-z]{3,}$|^[\u0600-\u06FF]{2,}$|^\d[\d,./-]{2,}$")


def tesseract_available() -> Optional[str]:
    """Path to tesseract, or None."""
    try:
        import pytesseract
    except ImportError:
        return None
    path = shutil.which("tesseract") or (WIN_TESSERACT if os.path.exists(WIN_TESSERACT) else None)
    if path:
        pytesseract.pytesseract.tesseract_cmd = path
    return path


def _langs() -> str:
    import pytesseract
    try:
        have = set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001
        have = {"eng"}
    return "+".join(l for l in ("eng", "urd") if l in have) or "eng"


@dataclass
class ImageResult:
    status: str                        # ocr | no_text_found_skipped | not_tested | too_small | error
    blocks: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    quick_words: list[str] = field(default_factory=list)
    mean_conf: Optional[float] = None
    size: Optional[tuple[int, int]] = None
    note: Optional[str] = None


def _prep(img):
    import cv2
    import numpy as np
    arr = np.array(img.convert("L"))
    h, w = arr.shape
    if max(h, w) < 1500:
        arr = cv2.resize(arr, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    _, arr = cv2.threshold(arr, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return arr


def ocr_image(data: bytes, source: str, id_prefix: str = "o") -> ImageResult:
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:  # noqa: BLE001
        return ImageResult("error", note=f"cannot open image: {e}")
    size = img.size
    if min(size) < settings.MIN_IMAGE_SIDE_PX:
        return ImageResult("too_small", size=size, note="icon-sized image, not sent to OCR")
    if not tesseract_available():
        return ImageResult("not_tested", size=size, note=f"not tested: tesseract missing ({INSTALL_HINT})")
    import pytesseract

    # quick check on a small grey copy
    small = img.convert("L")
    small.thumbnail((1000, 1000))
    d = pytesseract.image_to_data(small, output_type=pytesseract.Output.DICT, config="--psm 11")
    words = [w for w, c in zip(d["text"], d["conf"])
             if w.strip() and float(c) >= settings.OCR_WORD_MIN_CONF and REAL_WORD_RE.match(w.strip())]
    if len(words) < settings.OCR_QUICK_MIN_WORDS:
        return ImageResult("no_text_found_skipped", warnings=[f"no_text_found_skipped: {source}"],
                           quick_words=words, size=size)

    data_full = pytesseract.image_to_data(_prep(img), lang=_langs(), output_type=pytesseract.Output.DICT,
                                          config="--psm 3")
    lines: dict[tuple, list] = {}
    for i, w in enumerate(data_full["text"]):
        if not w.strip() or float(data_full["conf"][i]) < 0:
            continue
        k = (data_full["block_num"][i], data_full["par_num"][i], data_full["line_num"][i])
        lines.setdefault(k, []).append({"text": w, "conf": round(float(data_full["conf"][i]), 1)})
    blocks, confs = [], []
    for n, (k, ws) in enumerate(sorted(lines.items()), 1):
        c = sum(x["conf"] for x in ws) / len(ws)
        confs.extend(x["conf"] for x in ws)
        blocks.append({"id": f"{id_prefix}{n}", "type": "ocr_line", "text": " ".join(x["text"] for x in ws),
                       "confidence": round(c, 1), "words": ws, "source_image": source, "ocr": True})
    mean = round(sum(confs) / len(confs), 1) if confs else None
    return ImageResult("ocr", blocks, ["image_text_is_ocr_numbers_need_human_approval"], words, mean, size)
