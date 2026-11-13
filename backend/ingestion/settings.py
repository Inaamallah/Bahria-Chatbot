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
    {   # campus and department sub-sites (websiteId=...): the same page with the header box named "homepage"
        "name": "bu_campus_site",
        "header": "body > div.homepage",
        "main": "body > div.container-fluid",
        "footer": "body > div.content_container",
    },
]
# The page title is the first non-empty <h1> of the main box; when there is none (a teacher's profile
# has only <h2 class="faculty-name">) the first non-empty heading of these kinds is the title.
TITLE_HEADINGS_WITHOUT_H1 = ["h2", "h3"]
FOOTER_CANARY = "Shangrila Road"   # text that only appears in the footer
MIN_MAIN_TEXT_CHARS = 100          # "enough text" safety check
MIN_SHORT_PAGE_BODY_CHARS = 10     # below MIN_MAIN_TEXT_CHARS but with this much text besides the title: a short real page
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

# --- Personal data (owner's rule, 2026-10-13; replaces the blocking of guide §6.9) ----------
# What BU publishes openly on the crawled sites is public: merit lists, honours lists and other name
# lists are saved, parsed and chunked like any page. Pages behind a login are never fetched at all
# (BLOCKED_* host and path rules). Only national ID (CNIC) numbers are hidden in the saved text.
BLOCK_PERSONAL_DATA_PAGES = False    # True = old behaviour: title and link only for name lists
HIDE_CNIC_NUMBERS = True
CNIC_HIDDEN_TEXT = "[CNIC hidden]"

# --- A6 validate ----------------------------------------------------------
PER_CREDIT_HOUR_RANGE = (1_000, 50_000)
BIG_JUMP_RATIO = 0.30

# --- A7 chunk -------------------------------------------------------------
CHUNK_MIN_WORDS = 300
CHUNK_MAX_WORDS = 500
CHUNK_OVERLAP_WORDS = 40             # long PDF text only: the end of one part repeated at the start of the next
CHUNK_SMALL_SECTION_WORDS = 150      # top-level sections (and table groups) this small may share a chunk
CHUNK_TINY_WORDS = 30                # a text section this small always joins its neighbour
CHUNK_LABEL_MAX_WORDS = 12           # a short paragraph just before a table or a menu is a section label
TABLE_GROUPING_MAX_SHARE = 0.2       # a grouping column has at most this many distinct values per row
TABLE_GROUPING_MAX_LEVELS = 2        # e.g. Campus > Department
# columns that repeat but are not topics (job titles, durations, dates, money): never used for grouping
NOT_GROUPING_COLUMNS = (r"name|designation|title|duration|date|year|semester|term|credit|fee|amount|charge|"
                        r"total|phone|email|research|remark|s\.?\s?#|^sr|^no\b|serial")

# Context every chunk must carry (what, where, when, from which page).
# Sub-sites: the WebsiteID in a page's address. Read on 13 Oct 2026 from each sub-site's city logo
# and its pages. A campus sub-site gives its pages their campus; an office sub-site gives a name
# for the breadcrumb ("Alumni > About"). 0 and 1 are the main university site.
SUB_SITES = {
    2: {"campus": "E8"}, 3: {"campus": "H11"}, 4: {"campus": "LHR"}, 5: {"campus": "KHI"}, 6: {"campus": "IPP"},
    10: {"campus": "HSI"}, 11: {"campus": "HSK"},
    8: {"name": "Research, Innovation & Commercialization (ORIC)"}, 9: {"name": "Quality Assurance"},
    14: {"name": "Student Affairs"}, 15: {"name": "Alumni"}, 16: {"name": "BU Cares"},
}
SUB_SITE_IN_URL = r"[?&]websiteid=(\d+)"
CHUNK_TABLE_TITLE_MAX_WORDS = 100    # a table's own title lines, repeated in every part cut from it
CHUNK_PAGE_LEAD_WORDS = 40           # the first lines of a page, read for a campus name as a last resort
# A bare city is not a campus: "a study of patients in Karachi", "Bahria University, Islamabad" (the
# head office address). A city code counts only when the text names the campus in one of these ways.
CITY_IS_A_CAMPUS_WHEN = {
    "KHI": r"Karachi\W{0,3}Campus|(?:Bahria University|\bBU),?\s+Karachi|\bBUKC\b|\bKHI\b",
    "LHR": r"Lahore\W{0,3}Campus|(?:Bahria University|\bBU),?\s+Lahore|\bBULC\b|\bLHR\b",
    "ISB": r"Islamabad\W{0,3}Campus|\bBUIC\b|\bISB\b",
}
NOT_A_CAMPUS_NAME = r"(?:department|dept\.?|school|faculty)\s+of\s+professional\s+psychology"   # a department, not IPP
# a page title or a link text that names nothing
GENERIC_PAGE_TITLES = r"^(?:bahria university(?:\s+discovering knowledge)?|untitled|document|home|microsoft word.*|)$"
GENERIC_LINK_TEXTS = (r"^(?:click here|here|read more|learn more|more|view|view details|details|downloads?|"
                      r"open|link|pdf|apply now|evidence is attached.*)$")
SITE_NAME_LINK_TEXTS = r"^(?:bahria university(?:\s+discovering knowledge)?|www\..*|https?:.*)$"   # a link to the site itself
LINK_TEXT_TAIL = r"\s*\((?:download|click)\s+here\)\s*$"
# page types whose facts are tied to a term or a year: the check reports their chunks that name none
PAGE_TYPES_NEEDING_A_TERM = ("fee_structure", "academic_calendar", "admission_plan", "merit_list")
EMBED_MODEL = "BAAI/bge-m3"
EMBED_DIMENSIONS = 1024              # must match the chunk.embedding column (migration 0003)
EMBED_VOCABULARY_SIZE = 250002       # bge-m3's word pieces: the size of the chunk.sparse column
EMBED_MAX_TOKENS = 2048              # longer texts are cut here; the embed command counts how many were
EMBED_BATCH_SIZE = 4                 # texts per model call (CPU only on this machine)
EMBED_SAVE_EVERY = 32                # chunks per save: stopping loses at most this many (bigger = less model overhead)

# --- Retrieval: finding the chunks that answer a question (guide §8.4, §8.5) ----------------
CAMPUS_CODES = ("KHI", "LHR", "ISB", "E8", "H11", "IPP", "HSI", "HSK")
UNDERSTAND_GEMINI_MODELS = ("gemini-3.1-flash-lite",)       # keys: GEMINI_API_KEY / GROQ_API_KEY in .env; check the exact
UNDERSTAND_GROQ_MODELS = ("openai/gpt-oss-20b",)           # model names in your Google AI Studio / Groq console
UNDERSTAND_TIMEOUT_SECONDS = 20
RETRIEVE_PER_SEARCH = 40             # candidates taken from each of the three searches
RETRIEVE_RRF_K = 60                  # RRF: a chunk earns 1 / (K + rank) from each search
RETRIEVE_KEEP = 50                   # merged candidates kept (the reranker reads these)
RETRIEVE_ANSWER_CHUNKS = 8           # chunks returned
RETRIEVE_CAMPUS_BOOST = 1.25         # score x this for a chunk of the asked campus; university-wide chunks are kept as they are
RETRIEVE_OTHER_CAMPUS_FACTOR = 0.6   # score x this for a chunk that names a different campus
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"

# --- Generator: writes the reply from the retrieved chunks (guide Step 10, §8.6) ----------------
# Tried in this order; an error, a timeout or broken JSON moves on to the next model. IDs checked on 2026-11-04
# against the model lists of both keys. Each model has its own free quota (3.1 Flash-Lite is kept for Understand).
# Each entry: (provider, model, extra request settings that keep thinking off or low).
GENERATOR_MODELS = (
    ("gemini", "gemini-3.5-flash-lite", {"thinkingConfig": {"thinkingLevel": "minimal"}}),
    ("groq", "qwen/qwen3.8-27b", {"reasoning_effort": "none"}),                          # better Urdu; no thinking tokens
    ("groq", "openai/gpt-oss-120b", {"reasoning_effort": "low", "include_reasoning": False}),
)
GENERATOR_TIMEOUT_SECONDS = 20
GENERATOR_MAX_OUTPUT_TOKENS = 1024      # replies are a few sentences; the cap stops a runaway reply eating quota
GENERATOR_SOURCES_MAX_CHARS = 16000     # all chunk text sent to the writer (~4k tokens; Groq free tier: 8,000 tokens a minute)
GENERATOR_SOURCE_MIN_CHARS = 300        # a source that would get less room than this is left out
GENERATOR_HISTORY_TURNS = 3
GENERATOR_FALLBACK_LINKS = 3            # pages listed when no checked answer could be written
GENERATOR_HELP_URL = "https://www.bahria.edu.pk/"

# --- Chat API: what the React frontend calls (chat_api/, `python -m chat_api`) ----------------
CAMPUS_NAMES = {                        # the campus picker in the frontend; codes as in CAMPUS_CODES
    "KHI": "Karachi Campus", "LHR": "Lahore Campus", "ISB": "Islamabad Campus",
    "E8": "Islamabad E-8 Campus", "H11": "Islamabad H-11 Campus",
    "IPP": "Institute of Professional Psychology, Karachi",
    "HSI": "Health Sciences Campus, Islamabad", "HSK": "Health Sciences Campus, Karachi",
}
CHAT_API_HOST = "127.0.0.1"
CHAT_API_PORT = 8000
# The reranker scored best in the evaluations, but on this PC (CPU, torch 4 threads) it needs ~440 s for its
# 50 candidates (measured 2026-11-08; the rest of retrieval takes under 1 s), far too slow for a chat. Turn it on
# with a GPU or a faster CPU.
CHAT_API_RERANK = False
CHAT_API_HISTORY_MESSAGES = 6           # earlier messages (questions and replies) passed on for follow-ups
CHAT_API_MAX_QUESTION_CHARS = 1000
CHAT_API_SOURCE_PREVIEW_CHARS = 400     # chunk text shown under a source in the frontend
CHAT_API_ALLOWED_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")   # the Vite dev server

# --- Evaluation: DeepEval contextual recall / precision with a Groq judge (eval/evaluate_with_deepeval.py)
EVAL_JUDGE_MODEL = "openai/gpt-oss-120b"   # Groq model name; key: GROQ_API_KEY in .env
EVAL_CONTEXT_STEPS_CHARS = (20000, 15000, 11000, 8000)   # when Groq says 413 (free tier: 8,000 tokens a minute per model), the chunks are cut to these total sizes in turn
EVAL_JUDGE_TIMEOUT_SECONDS = 60
EVAL_JUDGE_RETRIES = 6               # tries per call when Groq says 429 (too many requests) or 5xx
EVAL_GEMINI_MODEL = "gemini-2.5-flash-lite"   # --judge gemini; key: GEMINI_API_KEY in .env (free tier: Google AI Studio)
EVAL_GEMINI_SECONDS_BETWEEN_CALLS = 4.5      # free tier counts requests per minute
EVAL_GEMINI_RETRIES = 10
EVAL_CLAUDE_MODEL = "sonnet"         # --judge claude: headless `claude -p` with your Claude Code login (no API key)
EVAL_CLAUDE_TIMEOUT_SECONDS = 300
EVAL_CLAUDE_RETRIES = 4
EVAL_WORKERS = 1                     # questions judged at the same time (--workers); 3 suits --judge claude
EVAL_PASS_SCORE = 0.5                # a question passes a metric at this score or above
# Generator evaluation (eval/run_generator.py): pause after each question so the free tier is not refused.
# Groq allows 8,000 tokens a minute per model and one question sends ~2-5k (twice after a rewrite).
EVAL_GENERATOR_PAUSE_SECONDS = {"gemini": 5, "groq": 40}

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
