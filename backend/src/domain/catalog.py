from sqlalchemy import text
from sqlalchemy.engine import Connection

from .inputs import Segment


TABLE = """
CREATE TEMPORARY TABLE transcript_segments (
    episode varchar(32) NOT NULL,
    ordinal integer NOT NULL,
    transcript text NOT NULL,
    tokens tsvector GENERATED ALWAYS AS
        (to_tsvector('simple'::regconfig, transcript)) STORED,
    PRIMARY KEY (episode, ordinal)
) ON COMMIT DROP
"""
INDEX_NAME = "transcript_tokens_gin"


def install(connection: Connection, segments: list[Segment]) -> None:
    connection.execute(text(TABLE))
    if segments:
        rows = [
            {"episode": segment.episode, "ordinal": segment.ordinal, "transcript": segment.transcript.lower()}
            for segment in segments
        ]
        connection.execute(text(
            "INSERT INTO transcript_segments (episode, ordinal, transcript) "
            "VALUES (:episode, :ordinal, :transcript)"
        ), rows)
    connection.execute(text(f"CREATE INDEX {INDEX_NAME} ON transcript_segments USING gin (tokens)"))
    connection.execute(text("ANALYZE transcript_segments"))
