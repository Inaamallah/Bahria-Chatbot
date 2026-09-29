"""Tables for the data collection pipeline (guide §7.3 plus page_url, link, crawl_run, fetch_log, alert).

Only what the data collection scope needs: no chunk, chat_log or quarantine tables.
Every version of a page is kept; `page_version.is_latest` marks the newest one.
Fact rows belong to one page version and carry their own validation result (flags only).

Revision ID: 0001
Revises:
Create Date: 2026-09-29
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

FACT_COLUMNS = """
  page_key            text NOT NULL,
  page_version        int  NOT NULL,
  fact_number         int  NOT NULL,          -- position in the parser's output for that version
  table_block         text,                   -- block id in the extracted document
  row_index           int,
  flags               text[] NOT NULL DEFAULT '{}',
  validation_outcome  text,                   -- PASS | PASS WITH FLAG | QUARANTINE (a severity label only)
  validation_reasons  text[] NOT NULL DEFAULT '{}',
  validation_info     text[] NOT NULL DEFAULT '{}',
  created_at          timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (page_key, page_version) REFERENCES page_version (page_key, version) ON DELETE CASCADE
"""

UPGRADE = f"""
CREATE TABLE crawl_run (
  id                serial PRIMARY KEY,
  lane              text NOT NULL,                     -- full-sweep | single-url
  started_at        timestamptz NOT NULL DEFAULT now(),
  ended_at          timestamptz,
  status            text NOT NULL DEFAULT 'running',   -- running | completed | paused | stopped | failed
  stop_reason       text,
  complete_sweep    boolean NOT NULL DEFAULT false,    -- a full sweep that ended without a limit or a stop
  max_pages         int,
  options           jsonb NOT NULL DEFAULT '{{}}',
  pages_fetched     int NOT NULL DEFAULT 0,
  pages_new         int NOT NULL DEFAULT 0,
  pages_changed     int NOT NULL DEFAULT 0,
  pages_unchanged   int NOT NULL DEFAULT 0,
  pages_failed      int NOT NULL DEFAULT 0,
  pages_skipped     int NOT NULL DEFAULT 0,
  requests_made     int NOT NULL DEFAULT 0,
  bytes_downloaded  bigint NOT NULL DEFAULT 0
);

CREATE TABLE page (
  key                  text PRIMARY KEY,                -- canonical key, e.g. page:4666
  website              text NOT NULL,                   -- www.bahria.edu.pk | int.bahria.edu.pk
  section              text NOT NULL,                   -- raw-file folder: pages, programmes, campuses, faculty, downloads, images, data-urls
  title_slug           text NOT NULL,                   -- raw-file folder name, fixed the first time the page is seen
  title                text,                            -- current title
  page_type            text,
  status               text NOT NULL DEFAULT 'active',  -- active | orphan | removed
  fetch_outcome        text,                            -- ok | skipped:<why> | type_not_supported_yet | error:<why>
  audience             text,                            -- international for int.bahria.edu.pk
  watch                boolean NOT NULL DEFAULT false,
  needs_js             boolean NOT NULL DEFAULT false,
  pii_blocked          boolean NOT NULL DEFAULT false,
  content_type         text,
  size_bytes           bigint,
  content_hash         text,                            -- fingerprint of the main content, latest version
  latest_version       int,
  duplicate_of         text REFERENCES page (key),      -- same main content as that page: kept as its alias
  depth                int,                             -- link depth from the homepage when first found
  found_from_key       text,                            -- the page whose link first led here
  found_via_url        text,                            -- that link's URL
  found_via_source     text,                            -- a | area | iframe | ... | sitemap | start
  first_seen_at        timestamptz NOT NULL DEFAULT now(),
  first_seen_in_run    int REFERENCES crawl_run (id),
  last_checked         timestamptz,
  last_changed_at      timestamptz,
  last_seen_in_sweep   int REFERENCES crawl_run (id),
  last_linked_in_sweep int REFERENCES crawl_run (id),
  sweeps_not_linked    int NOT NULL DEFAULT 0,          -- full sweeps in a row with no link to this page
  sweeps_gone          int NOT NULL DEFAULT 0,          -- full sweeps in a row with 404/410/redirect to home
  last_gone_in_sweep   int REFERENCES crawl_run (id)    -- last run in which it answered 404/410 or redirected home
);
CREATE INDEX page_content_hash ON page (content_hash);
CREATE INDEX page_page_type ON page (page_type);
CREATE INDEX page_status ON page (status);

CREATE TABLE page_url (
  url                  text PRIMARY KEY,                -- normalised URL; an alias of the page key
  page_key             text NOT NULL REFERENCES page (key),
  how                  text NOT NULL,                   -- requested | final | redirect | same_content
  first_seen_at        timestamptz NOT NULL DEFAULT now(),
  last_seen_in_sweep   int REFERENCES crawl_run (id)
);
CREATE INDEX page_url_page_key ON page_url (page_key);

CREATE TABLE page_version (
  page_key             text NOT NULL REFERENCES page (key),
  version              int NOT NULL,
  is_latest            boolean NOT NULL DEFAULT true,
  crawl_run_id         int REFERENCES crawl_run (id),
  fetched_at           timestamptz,
  requested_url        text,
  final_url            text,
  redirect_hops        jsonb,
  content_type         text,
  content_hash         text NOT NULL,
  raw_location         text,                            -- s3://<bucket>/<readable path>; NULL when deleted (pii_blocked)
  raw_sha256           text,
  raw_bytes            bigint,
  rendered_location    text,                            -- browser-rendered HTML, when Playwright was used
  ocr_pdf_location     text,                            -- PDF with the text layer ocrmypdf added
  extraction_method    text,
  text_source          text,
  ocr                  boolean,
  language             text,
  title                text,
  page_type            text,
  classification       jsonb,
  extracted_document   jsonb,                           -- Output 1; title and link only for pii_blocked pages
  warnings             text[] NOT NULL DEFAULT '{{}}',
  parse_summary        jsonb,                           -- parser, tables parsed, page flags, column map, footnotes, notes
  parser_note          text,
  validation           jsonb,                           -- page outcome, reasons, every check
  validation_outcome   text,
  javascript           jsonb,
  embedded_images      jsonb,
  not_tested           text[] NOT NULL DEFAULT '{{}}',
  removed_report_md    text,                            -- what extraction cut, for the readable export
  version_record       jsonb,                           -- what the next version is compared with
  created_at           timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (page_key, version)
);
CREATE UNIQUE INDEX page_version_one_latest ON page_version (page_key) WHERE is_latest;

CREATE TABLE link (
  id                   bigserial PRIMARY KEY,
  from_page_key        text NOT NULL REFERENCES page (key),
  to_url               text NOT NULL,                   -- normalised absolute URL, or the raw target when not a web URL
  to_page_key          text,
  anchor_text          text,
  location             text NOT NULL,                   -- header | main | footer | script | pdf
  source_tag           text NOT NULL,                   -- a | area | iframe | embed | object | option | onclick | meta_refresh | script | pdf_link | rendered_page | sitemap
  decision             text NOT NULL,                   -- follow | external | blocked | other_subdomain | video_or_audio | ...
  first_seen_in_sweep  int REFERENCES crawl_run (id),
  last_seen_in_sweep   int REFERENCES crawl_run (id),
  UNIQUE (from_page_key, to_url, location, source_tag)
);
CREATE INDEX link_to_url ON link (to_url);
CREATE INDEX link_to_page_key ON link (to_page_key);
CREATE INDEX link_decision ON link (decision);

CREATE TABLE fetch_log (
  id                   bigserial PRIMARY KEY,
  crawl_run_id         int REFERENCES crawl_run (id),
  url                  text NOT NULL,
  method               text NOT NULL DEFAULT 'http',     -- http | playwright
  status_code          int,
  bytes                bigint,
  elapsed_ms           int,
  error                text,
  attempt              int,
  content_type         text,
  fetched_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX fetch_log_run_url ON fetch_log (crawl_run_id, url);

CREATE TABLE alert (
  id                   serial PRIMARY KEY,
  crawl_run_id         int REFERENCES crawl_run (id),
  kind                 text NOT NULL,
  severity             text NOT NULL DEFAULT 'warning', -- info | warning | critical
  page_key             text,
  url                  text,
  message              text NOT NULL,
  details              jsonb,
  created_at           timestamptz NOT NULL DEFAULT now(),
  resolved_at          timestamptz
);

-- A3 repetition check: which pages a small text block was seen on (menus repeated on most pages
-- are relabelled nav). Needed by the existing extraction step; not a fact table.
CREATE TABLE block_repetition (
  block_hash           text NOT NULL,
  page_key             text NOT NULL,
  PRIMARY KEY (block_hash, page_key)
);

CREATE TABLE programme (
  id                   serial PRIMARY KEY,
  title                text NOT NULL,
  title_normalised     text NOT NULL UNIQUE,            -- lowercase, single spaces: one row per programme title
  level                text,                            -- undergraduate | graduate | doctorate, when a list says so
  duration_years       real
);

CREATE TABLE alias (
  id                   serial PRIMARY KEY,
  kind                 text NOT NULL,                   -- programme | campus
  alias_text           text NOT NULL,
  target               text NOT NULL,                   -- programme name or campus code
  programme_id         int REFERENCES programme (id),
  note                 text,
  confirmed            boolean NOT NULL DEFAULT false,
  source               text,
  UNIQUE (kind, alias_text)
);

CREATE TABLE fee_row (
  id                   bigserial PRIMARY KEY,
  programme_label_raw  text NOT NULL,
  programme            text,
  programme_id         int REFERENCES programme (id),
  section              text,
  campus_codes         text[] NOT NULL DEFAULT '{{}}',
  campus_label_raw     text,
  duration_years       real,
  per_credit_hour      int,
  first_sem_credit_hours int,
  first_sem_tuition    int,
  misc_per_semester    int,
  total_per_semester   int,
  terms                text[] NOT NULL DEFAULT '{{}}',
  term_status          text,
  raw                  jsonb,
  footnotes            jsonb,
  {FACT_COLUMNS}
);

CREATE TABLE allied_charge (
  id                   bigserial PRIMARY KEY,
  fee_head             text NOT NULL,
  amount               int,
  amount_raw           text,
  extra                jsonb,
  split_from_multiline boolean NOT NULL DEFAULT false,
  terms                text[] NOT NULL DEFAULT '{{}}',
  {FACT_COLUMNS}
);

CREATE TABLE calendar_event (
  id                   bigserial PRIMARY KEY,
  kind                 text NOT NULL,                   -- academic_calendar | admission_plan
  campus               text,
  campus_label_raw     text,
  section              text,
  programme            text,
  term                 text,
  activity             text NOT NULL,
  dates                text[] NOT NULL DEFAULT '{{}}',  -- ISO; '--03-01' when the year is unknown
  first_date           date,
  last_date            date,
  date_kind            text,
  date_status          text,                            -- confirmed | tentative | tbd | unparsed
  qualifier            text,
  year_known           boolean,
  weekday_raw          text,
  day_raw              text,
  weekday_check        text,
  raw_text             text,
  timing               text,                            -- past | upcoming | ongoing | partly_past | unknown
  caption_raw          text,
  extra                jsonb,
  {FACT_COLUMNS}
);

CREATE TABLE offering (
  id                   bigserial PRIMARY KEY,
  programme_id         int REFERENCES programme (id),
  programme_label_raw  text NOT NULL,
  campus               text,
  campus_label_raw     text,
  department           text,
  roadmap_id           int,
  duration_years       real,
  credit_hours         int,
  detail_url           text,
  {FACT_COLUMNS}
);

CREATE TABLE eligibility_rule (
  id                   bigserial PRIMARY KEY,
  programme_id         int REFERENCES programme (id),
  programme_label_raw  text,
  qualification        text,
  minimum_percent      real,
  note                 text,
  {FACT_COLUMNS}
);

CREATE TABLE faculty_member (
  id                   bigserial PRIMARY KEY,
  name                 text NOT NULL,
  normalised_name      text NOT NULL,
  designation          text,
  department           text,
  campus               text,
  campus_label_raw     text,
  profile_url          text,
  {FACT_COLUMNS}
);

CREATE TABLE contact (
  id                   bigserial PRIMARY KEY,
  office               text,
  campus               text,
  campus_label_raw     text,
  phone                text,
  email                text,
  address              text,
  {FACT_COLUMNS}
);
"""

TABLES = ["block_repetition", "contact", "faculty_member", "eligibility_rule", "offering", "calendar_event", "allied_charge",
          "fee_row", "alias", "programme", "alert", "fetch_log", "link", "page_version", "page_url", "page",
          "crawl_run"]


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
