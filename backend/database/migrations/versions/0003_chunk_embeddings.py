"""Embeddings on the chunk table (guide §6.10): what the meaning search reads.

`embedding` is the bge-m3 dense vector of the chunk's text (1,024 numbers, compared by cosine).
`sparse` is the same model's word weights (one weight per word piece of its 250,002-piece
vocabulary), for exact-word matching beside the `tsv` keyword index. `embedded_model` says which
model made them, so a change of model is noticed and those chunks are embedded again.

Needs the pgvector extension. It is not created here: the migrations run as the data_collection
login, which may not create extensions. The image (pgvector/pgvector:pg16-trixie) has it; on a new
install database/migrations/first-start creates it, on an existing database run once as the admin:
    docker exec <postgres container> sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "CREATE EXTENSION IF NOT EXISTS vector"'

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-13
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE chunk
  ADD COLUMN embedding      vector(1024),
  ADD COLUMN sparse         sparsevec(250002),
  ADD COLUMN embedded_model text,
  ADD COLUMN embedded_at    timestamptz;
CREATE INDEX chunk_embedding ON chunk USING hnsw (embedding vector_cosine_ops);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS chunk_embedding; "
               "ALTER TABLE chunk DROP COLUMN IF EXISTS embedding, DROP COLUMN IF EXISTS sparse, "
               "DROP COLUMN IF EXISTS embedded_model, DROP COLUMN IF EXISTS embedded_at")
