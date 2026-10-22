"""The chunk table (guide §6.10, §7.3): searchable pieces of each page's latest version.

One row per chunk. `text` starts with the chunk's breadcrumb; `tsv` is the keyword index PostgreSQL
keeps up to date by itself. `meta` holds the page labels (type, terms, url, …) and the chunk's own
source details (recipe, part, campus, department, blocks, table rows, PDF pages, clauses).
Chunks belong to one page version and are deleted with it.

No embedding column yet: the postgres:16 image has no pgvector. It is added together with the
embedding step (image pgvector/pgvector:pg16, column `embedding vector(1024)`).

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-12
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE chunk (
  id                   bigserial PRIMARY KEY,
  chunk_id             text NOT NULL UNIQUE,            -- <page key>#c<n>
  page_key             text NOT NULL,
  page_version         int  NOT NULL,
  position             int  NOT NULL,                   -- order within the page
  kind                 text NOT NULL,                   -- text | fact_sentence
  recipe               text NOT NULL,                   -- whole_page | section | table_group | pdf_section | fact_sentence
  breadcrumb           text NOT NULL,
  text                 text NOT NULL,                   -- breadcrumb + body: what search reads and answers quote
  body_words           int  NOT NULL,
  blocks               text[] NOT NULL DEFAULT '{}',    -- block ids in the page's extracted_document
  meta                 jsonb NOT NULL,
  tsv                  tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
  created_at           timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (page_key, page_version) REFERENCES page_version (page_key, version) ON DELETE CASCADE
);
CREATE INDEX chunk_page ON chunk (page_key, page_version);
CREATE INDEX chunk_tsv ON chunk USING gin (tsv);
CREATE INDEX chunk_meta ON chunk USING gin (meta jsonb_path_ops);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chunk CASCADE")
