from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, Computed, ForeignKey, Index, Integer, MetaData, String,
    Table, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import TSVECTOR


metadata = MetaData()
users = Table(
    "users", metadata,
    Column("email", String(160), primary_key=True),
    Column("role", String(16), nullable=False),
    Column("password_hash", String(256), nullable=False),
)
inputs = Table(
    "input_batches", metadata,
    Column("id", String(36), primary_key=True),
    Column("label", String(100), nullable=False),
    Column("owner", String(160), ForeignKey("users.email"), nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("is_demo", Boolean, nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
)
runs = Table(
    "runs", metadata,
    Column("id", String(36), primary_key=True),
    Column("input_id", String(36), ForeignKey("input_batches.id"), nullable=False),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Column("finished_at_ms", BigInteger),
    Column("attempts", Integer, nullable=False),
    Column("claim", String(36)),
    Column("lease_at_ms", BigInteger),
    Column("error", Text),
    Index("runs_claim_order", "status", "created_at_ms"),
)
results = Table(
    "run_evidence", metadata,
    Column("run_id", String(36), ForeignKey("runs.id"), primary_key=True),
    Column("checksum", String(64), nullable=False),
    Column("evidence", JSON, nullable=False),
)
audits = Table(
    "audit_events", metadata,
    Column("id", String(36), primary_key=True),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("action", String(24), nullable=False),
    Column("subject", String(36), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Index("audit_created", "created_at_ms"),
)

# --- Long-form transcripts -------------------------------------------------
# A transcript is addressed by (episode, ordinal) like the short segments, but
# may hold up to MAX_LONG_WORDS words and is assembled from shards that arrive
# out of order.  ``word_count`` is the authoritative total word count and must
# be registered before any shard is accepted.
transcripts = Table(
    "transcripts", metadata,
    Column("id", String(36), primary_key=True),
    Column("episode", String(32), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("speaker", String(32), nullable=False),
    Column("start_ms", BigInteger, nullable=False),
    Column("end_ms", BigInteger, nullable=False),
    Column("word_count", Integer, nullable=False),
    Column("owner", String(160), ForeignKey("users.email"), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    UniqueConstraint("episode", "ordinal", name="transcripts_key"),
)

# Every word of every accepted shard, keyed by its one-based position in the
# original transcript.  Used to prove coverage and to materialise chunks.
words = Table(
    "transcript_words", metadata,
    Column("episode", String(32), primary_key=True),
    Column("ordinal", Integer, primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("word", String(40), nullable=False),
)

# Accepted shard receipts.  ``checksum`` covers episode, ordinal, start_word
# and the word list, so a retry of an identical shard maps onto the same row
# and creates no duplicate.  ``(episode, ordinal, start_word)`` is unique: a
# second, different body at the same start is rejected wholesale before any of
# its words are written.
shards = Table(
    "transcript_shards", metadata,
    Column("id", String(36), primary_key=True),
    Column("episode", String(32), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("start_word", Integer, nullable=False),
    Column("word_count", Integer, nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("owner", String(160), ForeignKey("users.email"), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    UniqueConstraint("episode", "ordinal", "start_word", name="shards_key"),
)

# Bounded overlapping chunks of a fully covered transcript.  Each chunk keeps
# its absolute starting word so hits can be reported back in original
# coordinates.
chunks = Table(
    "transcript_chunks", metadata,
    Column("episode", String(32), primary_key=True),
    Column("ordinal", Integer, primary_key=True),
    Column("chunk_no", Integer, primary_key=True),
    Column("start_word", Integer, nullable=False),
    Column("end_word", Integer, nullable=False),
    Column("body", Text, nullable=False),
    Column("tokens", TSVECTOR, Computed("to_tsvector('simple'::regconfig, body)", persisted=True)),
    Index("chunks_tokens_gin", "tokens", postgresql_using="gin"),
    Index("chunks_key", "episode", "ordinal"),
)

# One row per transcript that has a complete chunk index.  Search refuses to run
# until a row exists here.
indexes = Table(
    "transcript_indexes", metadata,
    Column("episode", String(32), primary_key=True),
    Column("ordinal", Integer, primary_key=True),
    Column("word_count", Integer, nullable=False),
    Column("chunk_count", Integer, nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("built_at_ms", BigInteger, nullable=False),
)

# Persisted search request/response pairs so a download can be re-served from
# the evidence of the original indexed run rather than re-deriving hits.
searches = Table(
    "transcript_searches", metadata,
    Column("id", String(36), primary_key=True),
    Column("episode", String(32), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("request", JSON, nullable=False),
    Column("evidence", JSON, nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Index("searches_created", "created_at_ms"),
)
