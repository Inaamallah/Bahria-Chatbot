"""Collector settings (guide §6.4, §6.5, Appendix A/B).

Everything a scheduled run and the test command share lives here, so both
behave the same way.
"""
from __future__ import annotations

import os
import re
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Karachi")

# --- A1 fetch rules (§6.4) -------------------------------------------------
ALLOWED_HOSTS = {"www.bahria.edu.pk", "int.bahria.edu.pk"}
BLOCKED_HOST_RE = re.compile(
    r"(^|\.)(cms\.bahria\.edu\.pk|heyzine\.com|facebook\.com|fb\.com|twitter\.com|x\.com|"
    r"instagram\.com|linkedin\.com|youtube\.com|youtu\.be|tiktok\.com|whatsapp\.com|"
    r"wa\.me|t\.me|pinterest\.com)$|(^|\.)(webmail|mail|outlook)\.",
    re.I,
)
# /Logins/ paths, webmail, and login / logout / sign-in links (never fetched)
BLOCKED_PATH_RE = re.compile(r"/logins?/|/webmail|/log-?(in|out|off)(\.aspx?)?(/|$)|/sign-?(in|out)(/|$)", re.I)
# link text that marks a login or logout link, whatever the URL
LOGIN_LINK_TEXT_RE = re.compile(r"^\s*(log\s*-?\s*(in|out|off)|sign\s*-?\s*(in|out))\s*$", re.I)
MEDIA_EXT_RE = re.compile(
    r"\.(mp4|m4v|mov|avi|wmv|flv|mkv|webm|mpe?g|3gp|mp3|wav|ogg|oga|m4a|aac|wma|flac)$", re.I
)

REQUESTS_PER_SECOND = 1.0       # in total, across all workers
MAX_CONCURRENCY = 2             # requests in flight at once, in total
PAGES_IN_PROGRESS = 4           # pages the crawl processes at once (CPU work); requests stay at MAX_CONCURRENCY
PDF_WORKER_PROCESSES = 3        # processes for PDF extraction during the crawl (4-core machine)
MAX_BYTES = 50 * 1024 * 1024    # skip files over 50 MB
REQUEST_TIMEOUT_S = 30.0
MAX_RETRIES = 4                 # on 429 / 503 / timeouts
BACKOFF_BASE_S = 2.0            # 2, 4, 8, 16 s ...
MAX_REDIRECTS = 10
RUN_FAILURE_STOP_RATIO = 0.20   # stop the run if more than 20% of fetches fail
STABILITY_RECHECK_DELAY_S = 5.0


def user_agent() -> str:
    email = os.environ.get("BU_BOT_CONTACT", "").strip()
    if not email:
        raise RuntimeError(
            "BU_BOT_CONTACT is not set. Set it to the contact email for the User-Agent, "
            "e.g.  $env:BU_BOT_CONTACT = 'you@example.com'"
        )
    return f"BU-InfoBot/1.0 (+contact: {email})"


# --- A3 extraction (§6.5, Appendix B) --------------------------------------
TEMPLATES = [
    {
        "name": "bu_standard",
        "header": "body > div.contentpage",
        "main": "body > div.container-fluid",
        "footer": "body > div.content_container",
    },
]
FOOTER_CANARY = "Shangrila Road"   # text that only appears in the footer
MIN_MAIN_TEXT_CHARS = 100          # "enough text" safety check
NEAR_EMPTY_CHARS = 200             # below this the page may be JavaScript-loaded
JUNK_TAGS = ["script", "style", "iframe", "noscript"]

# Producer / creator strings that mean the PDF text layer came from OCR.
OCR_PRODUCER_RE = re.compile(
    r"ABBYY|FineReader|OmniPage|Readiris|Tesseract|OCRmyPDF|Paper Capture|ScanSoft|"
    r"Kofax|Nuance|PDF-?XChange.*OCR|Capture ?Perfect|ScanSnap|NAPS2",
    re.I,
)

MAX_IMAGES_PER_PAGE = 20
MIN_IMAGE_SIDE_PX = 80           # smaller images are icons; not sent to OCR
OCR_QUICK_MIN_WORDS = 3          # "real words" needed to count as a text image
OCR_WORD_MIN_CONF = 60

# --- A4 classify ----------------------------------------------------------
# Approximate term windows (month ranges) used to mark terms current / upcoming /
# archived. Admin-editable; confirm with the Registrar's office.
TERM_WINDOWS = {
    "spring": ((2, 1), (6, 30)),   # Feb 1 .. Jun 30, same year
    "summer": ((7, 1), (8, 31)),
    "fall": ((9, 1), (1, 31)),     # Sep 1 .. Jan 31 of the next year
}
CRITICAL_PAGE_TYPES = {"fee_structure", "academic_calendar", "admission_plan", "merit_list"}

# --- A6 validate ----------------------------------------------------------
PER_CREDIT_HOUR_RANGE = (1_000, 50_000)
BIG_JUMP_RATIO = 0.30

# --- A7 chunk -------------------------------------------------------------
CHUNK_MIN_WORDS = 300
CHUNK_MAX_WORDS = 500
EMBED_MODEL = "BAAI/bge-m3"

# --- Crawl: finding every page (guide §6.3, §6.4; limits set by the project owner) ----------
START_URL = "https://www.bahria.edu.pk/home/index"     # the only starting point
MAX_LINK_DEPTH = 12                  # links deeper than this from the homepage are not followed
MAX_PAGES_PER_RUN = 20_000           # safety cap; the real site is about 10,000+ pages
MAX_URLS_PER_PATTERN = 2_000         # one URL pattern producing more than this is a trap
MAX_URL_LENGTH = 500
MAX_REPEATED_PATH_SEGMENTS = 3       # /a/b/a/b/a/b... is a trap
# Query parameters that name a page (kept in the trap pattern); every other value is a wildcard,
# so endless ?page=N, ?date=..., ?sort=... variations of one page count as one pattern.
PAGE_ID_PARAM_RE = re.compile(r"id$|^programtype$|^campus$", re.I)
BAHRIA_DOMAIN_RE = re.compile(r"(^|\.)bahria\.edu\.pk$", re.I)
MIN_REQUESTS_BEFORE_FAILURE_STOP = 50   # the 20% failure rule is checked after this many requests
# Automatic slow-down: if the median response time of the last SLOWDOWN_WINDOW requests is more
# than SLOWDOWN_FACTOR x "normal" (median of the first SLOWDOWN_BASELINE requests), halve the speed;
# go back to full speed when it falls under SLOWDOWN_RECOVER_FACTOR x normal.
SLOWDOWN_BASELINE = 30
SLOWDOWN_WINDOW = 20
SLOWDOWN_FACTOR = 2.0
SLOWDOWN_RECOVER_FACTOR = 1.5
# File types (guide §5.2 plus office files). Old binary .doc/.ppt have no simple reader.
OFFICE_TYPES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.ms-excel": "xls",
    "application/msword": "doc",
    "application/vnd.ms-powerpoint": "ppt",
}
OFFICE_EXTENSIONS = {"docx", "xlsx", "pptx", "xls", "doc", "ppt"}
OFFICE_NOT_SUPPORTED_YET = {"doc", "ppt"}
# Big crawls run at night in Pakistan (guide §6.4): 23:00-07:00 Asia/Karachi.
NIGHT_START, NIGHT_END = "23:00", "07:00"
