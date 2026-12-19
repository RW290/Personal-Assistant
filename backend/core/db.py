"""The database: Replit's Postgres. Every call opens its own connection, does its work and closes it."""
import psycopg
from psycopg.rows import dict_row

TABLES = """
CREATE TABLE IF NOT EXISTS approvals (
    id text PRIMARY KEY,
    summary text NOT NULL,
    service text NOT NULL,
    reason text NOT NULL,
    tool text NOT NULL,
    arguments jsonb NOT NULL,
    tools_used jsonb NOT NULL,
    request text NOT NULL,
    request_id text NOT NULL,
    status text NOT NULL,
    created_at timestamptz NOT NULL,
    decided_at timestamptz,
    result text
);
CREATE TABLE IF NOT EXISTS actions (
    id bigserial PRIMARY KEY,
    time timestamptz NOT NULL,
    request_id text NOT NULL,
    request text NOT NULL,
    tool text NOT NULL,
    arguments jsonb NOT NULL,
    reason text NOT NULL,
    ok boolean NOT NULL,
    error text,
    duration_ms integer NOT NULL,
    note text NOT NULL,
    what text NOT NULL,
    service text NOT NULL,
    problem text NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation (
    id text PRIMARY KEY,
    time timestamptz NOT NULL,
    asked text NOT NULL,
    answer text NOT NULL,
    title text NOT NULL,
    waiting jsonb NOT NULL
);
ALTER TABLE conversation ADD COLUMN IF NOT EXISTS conversation_id text;
DELETE FROM conversation WHERE conversation_id IS NULL;
CREATE TABLE IF NOT EXISTS conversations (
    id text PRIMARY KEY,
    title text NOT NULL,
    started timestamptz NOT NULL,
    updated timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS conversation_by_chat ON conversation (conversation_id, time);
CREATE TABLE IF NOT EXISTS memories (
    id text PRIMARY KEY,
    time timestamptz NOT NULL,
    text text NOT NULL
);
ALTER TABLE memories ADD COLUMN IF NOT EXISTS embedding real[];
ALTER TABLE memories ADD COLUMN IF NOT EXISTS pinned boolean NOT NULL DEFAULT false;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS search tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED;
CREATE INDEX IF NOT EXISTS memories_search ON memories USING gin (search);
CREATE TABLE IF NOT EXISTS people (
    id text PRIMARY KEY,
    name text NOT NULL,
    relation text NOT NULL,
    time timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS people_links (
    id text PRIMARY KEY,
    a text NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    b text NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    relation text NOT NULL,
    time timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS people_notes (
    id text PRIMARY KEY,
    person_id text NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    sealed text NOT NULL,
    time timestamptz NOT NULL
);
ALTER TABLE people ADD COLUMN IF NOT EXISTS embedding real[];
ALTER TABLE people_notes ADD COLUMN IF NOT EXISTS embedding real[];
CREATE TABLE IF NOT EXISTS reflections (
    id text PRIMARY KEY,
    time timestamptz NOT NULL,
    sealed text NOT NULL
);
CREATE TABLE IF NOT EXISTS vault (
    id integer PRIMARY KEY CHECK (id = 1),
    public_key text NOT NULL,
    by_passkey text NOT NULL,
    by_recovery text NOT NULL,
    credential_id text NOT NULL,
    salt text NOT NULL,
    minutes integer NOT NULL
);
CREATE TABLE IF NOT EXISTS replies (
    id text PRIMARY KEY,
    time timestamptz NOT NULL,
    title text NOT NULL,
    message text NOT NULL,
    heard boolean NOT NULL
);
CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint text PRIMARY KEY,
    p256dh text NOT NULL,
    auth text NOT NULL,
    time timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key text PRIMARY KEY,
    value text NOT NULL
);
CREATE TABLE IF NOT EXISTS spending (
    month text PRIMARY KEY,
    dollars double precision NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    id text PRIMARY KEY,
    kind text NOT NULL,
    text text NOT NULL,
    person_id text,
    url text NOT NULL DEFAULT '',
    time timestamptz NOT NULL
);
ALTER TABLE items ADD COLUMN IF NOT EXISTS url text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS value_entries (
    id text PRIMARY KEY,
    layer text NOT NULL,
    text text NOT NULL,
    example text NOT NULL,
    time timestamptz NOT NULL,
    retired timestamptz,
    replaces text
);
CREATE TABLE IF NOT EXISTS decisions (
    id text PRIMARY KEY,
    time timestamptz NOT NULL,
    situation text NOT NULL,
    chose text NOT NULL,
    why text NOT NULL,
    value_ids jsonb NOT NULL,
    source text NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id text PRIMARY KEY,
    person_id text NOT NULL,
    cents bigint NOT NULL,
    direction text NOT NULL,
    what text NOT NULL,
    day date NOT NULL,
    settled boolean NOT NULL,
    time timestamptz NOT NULL
);
"""


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=10)


def create_tables(url: str) -> None:
    with connect(url) as connection:
        connection.execute(TABLES)


# pgvector stores embeddings as a vector type with distance operators (<=> is cosine distance). The column has no
# fixed size, so any embedding model works; with at most 100 memories an exact scan is faster than an index.
VECTORS = """
CREATE EXTENSION IF NOT EXISTS vector;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS embedding_v vector;
UPDATE memories SET embedding_v = embedding::vector WHERE embedding IS NOT NULL AND embedding_v IS NULL;
"""


def add_vectors(url: str) -> bool:
    """Turns on pgvector. False when the database doesn't offer it; search then runs in Python instead."""
    try:
        with connect(url) as connection:
            connection.execute(VECTORS)
        return True
    except psycopg.Error:
        return False
