"""Persistence for long-form transcripts, shards, chunk indexes and searches.

Every mutation runs in a single transaction that first locks the transcript
row.  That serialises concurrent shard supplements for one transcript, so two
writers racing on the same word positions can never interleave: one wins, the
other either observes identical words (retry) or is rejected as a whole.
"""

from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Connection

from src.constants import Action
from src.database import engine
from src.domain import longform
from src.domain.errors import (
    CoverageIncomplete, IndexNotBuilt, TranscriptConflict, TranscriptNotFound,
)
from src.encoding import checksum, new_id, now_ms
from src.models import chunks, indexes, searches, shards, transcripts, words
from src.repositories.audit import record

MAX_REPORTED_CONFLICTS = 20
CHUNK_INDEX_NAME = "chunks_tokens_gin"


def _stored_positions(connection: Connection, episode: str, ordinal: int) -> list[int]:
    rows = connection.execute(
        select(words.c.position)
        .where(words.c.episode == episode, words.c.ordinal == ordinal)
        .order_by(words.c.position)
    )
    return [row.position for row in rows]


def _stored_words(connection: Connection, episode: str, ordinal: int,
                  start_word: int, end_word: int) -> dict[int, str]:
    rows = connection.execute(
        select(words.c.position, words.c.word).where(
            words.c.episode == episode, words.c.ordinal == ordinal,
            words.c.position >= start_word, words.c.position <= end_word,
        )
    )
    return {row.position: row.word for row in rows}


def _coverage(connection: Connection, episode: str, ordinal: int, word_count: int) -> dict:
    present = _stored_positions(connection, episode, ordinal)
    gaps, ranges = longform.coverage(present, word_count)
    return {
        "word_count": word_count,
        "covered_words": len(present),
        "complete": not gaps,
        "ranges": ranges,
        "gaps": gaps,
    }


def _index_row(connection: Connection, episode: str, ordinal: int):
    return connection.execute(
        select(indexes).where(indexes.c.episode == episode, indexes.c.ordinal == ordinal)
    ).mappings().first()


def _index_summary(row) -> dict:
    if row is None:
        return {"built": False}
    return {
        "built": True,
        "word_count": row["word_count"],
        "chunk_count": row["chunk_count"],
        "checksum": row["checksum"],
        "built_at_ms": row["built_at_ms"],
    }


def _shard_rows(connection: Connection, episode: str, ordinal: int) -> list[dict]:
    rows = connection.execute(
        select(shards.c.start_word, shards.c.word_count, shards.c.checksum, shards.c.created_at_ms)
        .where(shards.c.episode == episode, shards.c.ordinal == ordinal)
        .order_by(shards.c.start_word)
    ).mappings()
    return [dict(row) for row in rows]


def describe(connection: Connection, row, coverage: dict | None = None,
             index_row=None) -> dict:
    episode, ordinal = row["episode"], row["ordinal"]
    coverage = coverage or _coverage(connection, episode, ordinal, row["word_count"])
    index_row = index_row if index_row is not None else _index_row(connection, episode, ordinal)
    return {
        "episode": episode,
        "ordinal": ordinal,
        "speaker": row["speaker"],
        "start_ms": row["start_ms"],
        "end_ms": row["end_ms"],
        "word_count": row["word_count"],
        "registered_at_ms": row["created_at_ms"],
        "coverage": coverage,
        "shards": _shard_rows(connection, episode, ordinal),
        "index": _index_summary(index_row),
        "ready_for_search": coverage["complete"] and index_row is not None,
    }


def _lock(connection: Connection, episode: str, ordinal: int):
    row = connection.execute(
        select(transcripts).where(
            transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
        ).with_for_update()
    ).mappings().first()
    if row is None:
        raise TranscriptNotFound(f"Transcript {episode}#{ordinal} is not registered")
    return row


def register(episode: str, ordinal: int, speaker: str, start_ms: int, end_ms: int,
             word_count: int, actor: str) -> dict:
    values = {
        "id": new_id(), "episode": episode, "ordinal": ordinal, "speaker": speaker,
        "start_ms": start_ms, "end_ms": end_ms, "word_count": word_count,
        "owner": actor, "created_at_ms": now_ms(),
    }
    try:
        with engine.begin() as connection:
            existing = connection.execute(
                select(transcripts).where(
                    transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
                )
            ).mappings().first()
            if existing is not None:
                return _registration_result(connection, existing, values)
            connection.execute(transcripts.insert().values(**values))
            record(connection, actor, Action.REGISTER, f"{episode}#{ordinal}")
    except IntegrityError:
        # Lost a race on the unique key; fall back to the stored row.
        with engine.begin() as connection:
            existing = connection.execute(
                select(transcripts).where(
                    transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
                )
            ).mappings().first()
            if existing is None:
                raise
            return _registration_result(connection, existing, values)
    with engine.begin() as connection:
        row = connection.execute(
            select(transcripts).where(
                transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
            )
        ).mappings().one()
        return describe(connection, row)


def _registration_result(connection: Connection, existing, values: dict) -> dict:
    """Re-registration is idempotent only when the metadata is identical."""
    fields = ("speaker", "start_ms", "end_ms", "word_count")
    mismatched = [field for field in fields if existing[field] != values[field]]
    if mismatched:
        raise TranscriptConflict(
            "Transcript is already registered with different metadata",
            [{"field": field, "stored": existing[field], "incoming": values[field]}
             for field in mismatched],
        )
    return describe(connection, existing)


def get(episode: str, ordinal: int) -> dict:
    with engine.begin() as connection:
        row = connection.execute(
            select(transcripts).where(
                transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
            )
        ).mappings().first()
        if row is None:
            raise TranscriptNotFound(f"Transcript {episode}#{ordinal} is not registered")
        return describe(connection, row)


def list_transcripts(limit: int, offset: int) -> list[dict]:
    query = select(
        transcripts.c.episode, transcripts.c.ordinal, transcripts.c.speaker,
        transcripts.c.word_count, transcripts.c.created_at_ms,
    ).order_by(transcripts.c.created_at_ms.desc(), transcripts.c.id.desc())
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(query.limit(limit).offset(offset)).mappings()]


def add_shard(episode: str, ordinal: int, start_word: int, transcript_text: str,
              actor: str) -> dict:
    incoming = longform.normalize_words(transcript_text)
    if not incoming:
        raise ValueError("A shard must contain at least one word")
    if len(incoming) > longform.MAX_LONG_WORDS:
        raise ValueError("A shard cannot contain more than 20000 words")
    end_word = start_word + len(incoming) - 1
    receipt = {
        "id": new_id(), "episode": episode, "ordinal": ordinal,
        "start_word": start_word, "word_count": len(incoming),
        "checksum": checksum({"episode": episode, "ordinal": ordinal,
                              "start_word": start_word, "words": incoming}),
        "owner": actor, "created_at_ms": now_ms(),
    }
    with engine.begin() as connection:
        row = _lock(connection, episode, ordinal)
        if end_word > row["word_count"]:
            raise ValueError(
                f"Shard covers word {end_word} but the transcript has only "
                f"{row['word_count']} words"
            )
        result = _write_shard(connection, row, start_word, incoming, receipt, actor)
        coverage = _coverage(connection, episode, ordinal, row["word_count"])
        index_row = _index_row(connection, episode, ordinal)
        result["coverage"] = coverage
        result["index"] = _index_summary(index_row)
        result["ready_for_search"] = coverage["complete"] and index_row is not None
        return result


def _write_shard(connection: Connection, row, start_word: int, incoming: list[str],
                 receipt: dict, actor: str) -> dict:
    episode, ordinal = row["episode"], row["ordinal"]
    existing_receipt = connection.execute(
        select(shards.c.checksum).where(
            shards.c.episode == episode, shards.c.ordinal == ordinal,
            shards.c.start_word == start_word,
        )
    ).scalar_one_or_none()
    if existing_receipt is not None:
        if existing_receipt != receipt["checksum"]:
            raise TranscriptConflict(
                "Another shard already starts at this word position with different text",
                _conflicts(connection, episode, ordinal, start_word, incoming)[:MAX_REPORTED_CONFLICTS],
            )
        # Identical retry: acknowledge without adding a receipt or any words.
        return {"accepted": True, "duplicate": True, "shard": _receipt_view(receipt),
                "words_written": 0}

    stored = _stored_words(connection, episode, ordinal, start_word,
                           start_word + len(incoming) - 1)
    conflicts = [
        {"position": start_word + offset, "stored": stored[start_word + offset],
         "incoming": word}
        for offset, word in enumerate(incoming)
        if start_word + offset in stored and stored[start_word + offset] != word
    ]
    if conflicts:
        # Reject the whole shard; no word is written and no receipt is kept.
        raise TranscriptConflict(
            "Shard disagrees with words already stored at overlapping positions",
            conflicts[:MAX_REPORTED_CONFLICTS],
        )

    fresh = [
        {"episode": episode, "ordinal": ordinal, "position": start_word + offset, "word": word}
        for offset, word in enumerate(incoming)
        if start_word + offset not in stored
    ]
    try:
        # A savepoint keeps the failure local: if a racing transaction slipped a
        # word in after our lock-free read, the unique key aborts this shard only.
        with connection.begin_nested():
            if fresh:
                connection.execute(words.insert(), fresh)
            connection.execute(shards.insert().values(**receipt))
    except IntegrityError as error:
        raise TranscriptConflict(
            "Shard conflicts with data written concurrently at the same positions",
            _conflicts(connection, episode, ordinal, start_word, incoming)[:MAX_REPORTED_CONFLICTS],
        ) from error
    record(connection, actor, Action.SHARD, f"{episode}#{ordinal}@{start_word}")
    return {"accepted": True, "duplicate": False, "shard": _receipt_view(receipt),
            "words_written": len(fresh)}


def _conflicts(connection: Connection, episode: str, ordinal: int, start_word: int,
               incoming: list[str]) -> list[dict]:
    stored = _stored_words(connection, episode, ordinal, start_word,
                           start_word + len(incoming) - 1)
    return [
        {"position": start_word + offset, "stored": stored[start_word + offset],
         "incoming": word}
        for offset, word in enumerate(incoming)
        if start_word + offset in stored and stored[start_word + offset] != word
    ]


def _receipt_view(receipt: dict) -> dict:
    return {
        "start_word": receipt["start_word"], "word_count": receipt["word_count"],
        "checksum": receipt["checksum"],
    }


def build_index(episode: str, ordinal: int, actor: str) -> dict:
    with engine.begin() as connection:
        row = _lock(connection, episode, ordinal)
        coverage = _coverage(connection, episode, ordinal, row["word_count"])
        if not coverage["complete"]:
            raise CoverageIncomplete(
                "Transcript still has gaps and cannot be indexed", coverage["gaps"]
            )
        ordered = connection.execute(
            select(words.c.position, words.c.word).where(
                words.c.episode == episode, words.c.ordinal == ordinal
            ).order_by(words.c.position)
        ).all()
        body_words = [item.word for item in ordered]
        if len(body_words) != row["word_count"]:
            raise CoverageIncomplete(
                "Transcript word count does not match its registration",
                [{"start_word": len(body_words) + 1, "end_word": row["word_count"],
                  "words": row["word_count"] - len(body_words)}],
            )
        index_checksum = checksum({"episode": episode, "ordinal": ordinal, "words": body_words})
        existing = _index_row(connection, episode, ordinal)
        if existing is not None and existing["checksum"] == index_checksum:
            return describe(connection, row, coverage, existing)

        connection.execute(delete(chunks).where(
            chunks.c.episode == episode, chunks.c.ordinal == ordinal
        ))
        connection.execute(delete(indexes).where(
            indexes.c.episode == episode, indexes.c.ordinal == ordinal
        ))
        rows = []
        for chunk_no, start, end in longform.plan_chunks(row["word_count"]):
            rows.append({
                "episode": episode, "ordinal": ordinal, "chunk_no": chunk_no,
                "start_word": start + 1, "end_word": end,
                "body": " ".join(body_words[start:end]),
            })
        connection.execute(chunks.insert(), rows)
        connection.execute(indexes.insert().values(
            episode=episode, ordinal=ordinal, word_count=row["word_count"],
            chunk_count=len(rows), checksum=index_checksum, built_at_ms=now_ms(),
        ))
        record(connection, actor, Action.INDEX, f"{episode}#{ordinal}")
        fresh = _index_row(connection, episode, ordinal)
        return describe(connection, row, coverage, fresh)


CANDIDATES = """
SELECT chunk_no, start_word, end_word, body
FROM transcript_chunks
WHERE episode = :episode AND ordinal = :ordinal
  AND tokens @@ CAST(:query AS tsquery)
ORDER BY chunk_no
"""


def _candidate_chunks(connection: Connection, episode: str, ordinal: int,
                      conjunction: str) -> list[dict]:
    rows = connection.execute(text(CANDIDATES), {
        "episode": episode, "ordinal": ordinal, "query": conjunction,
    }).mappings()
    return [dict(row) for row in rows]


def _collect_nodes(node: dict) -> list[dict]:
    return [node, *(child for plan in node.get("Plans", []) for child in _collect_nodes(plan))]


def _explain(connection: Connection, episode: str, ordinal: int, conjunction: str) -> dict:
    """Record the plan for the phrase predicate itself, GIN forced to the fore.

    As documented in the project limits, the seqscan-disabled plan exists only
    to prove the GIN phrase-predicate path is reachable; it is not a latency
    measurement.  A small transcript may still make the planner prefer the
    primary-key index for the filtered query, so the predicate is explained on
    its own to confirm the GIN path rather than to claim a plan choice.
    """
    original = connection.scalar(text("SHOW enable_seqscan"))
    connection.execute(text("SET LOCAL enable_seqscan = off"))
    try:
        plan = connection.scalar(
            text("EXPLAIN (FORMAT JSON) SELECT chunk_no FROM transcript_chunks "
                 "WHERE tokens @@ CAST(:query AS tsquery)"),
            {"query": conjunction},
        )
    finally:
        connection.execute(text("SELECT set_config('enable_seqscan', :v, true)"),
                           {"v": original})
    nodes = _collect_nodes(plan[0]["Plan"])
    types = [node["Node Type"] for node in nodes]
    return {
        "scope": "chunk_phrase_predicate",
        "node_types": types,
        "uses_gin": any(node.get("Index Name") == CHUNK_INDEX_NAME for node in nodes),
        "seqscan_disabled": True,
    }


def search(episode: str, ordinal: int, terms: list[str], distances: list[int],
           actor: str) -> dict:
    conjunction = longform.conjunction(terms)
    with engine.begin() as connection:
        row = connection.execute(
            select(transcripts).where(
                transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
            )
        ).mappings().first()
        if row is None:
            raise TranscriptNotFound(f"Transcript {episode}#{ordinal} is not registered")
        coverage = _coverage(connection, episode, ordinal, row["word_count"])
        index_row = _index_row(connection, episode, ordinal)
        if not coverage["complete"]:
            raise CoverageIncomplete(
                "Transcript still has gaps and cannot be searched", coverage["gaps"]
            )
        if index_row is None:
            raise IndexNotBuilt("Transcript is complete but its search index is not built")

        candidates = _candidate_chunks(connection, episode, ordinal, conjunction)
        hits: dict[tuple[int, ...], dict] = {}
        for chunk in candidates:
            decoded = chunk["body"].split()
            for relative in longform.positions_in(decoded, terms, distances):
                absolute = tuple(chunk["start_word"] + position - 1 for position in relative)
                hits.setdefault(absolute, {
                    "start_word": absolute[0],
                    "end_word": absolute[-1],
                    "word_positions": list(absolute),
                })
        ordered = [hits[key] for key in sorted(hits)]
        evidence = {
            "episode": episode,
            "ordinal": ordinal,
            "word_count": row["word_count"],
            "terms": terms,
            "distances": distances,
            "hit_count": len(ordered),
            "hits": ordered,
            "candidate_chunk_count": len(candidates),
            "chunks_scanned": len(candidates),
            "index": _index_summary(index_row),
            "gin_plan": _explain(connection, episode, ordinal, conjunction),
        }
        search_id = new_id()
        connection.execute(searches.insert().values(
            id=search_id, episode=episode, ordinal=ordinal, actor=actor,
            request={"terms": terms, "distances": distances},
            evidence=evidence, created_at_ms=now_ms(),
        ))
        record(connection, actor, Action.SEARCH, search_id)
        return {
            "id": search_id, "episode": episode, "ordinal": ordinal,
            "checksum": checksum(evidence), "evidence": evidence,
        }


def get_search(search_id: str):
    with engine.connect() as connection:
        row = connection.execute(
            select(searches).where(searches.c.id == search_id)
        ).mappings().first()
        return dict(row) if row else None
