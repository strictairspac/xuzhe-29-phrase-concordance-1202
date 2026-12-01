"""Long transcript sharding and word-position phrase search.

A transcript segment may hold up to ``MAX_LONG_WORDS`` words.  PostgreSQL's
``tsvector`` stops recording token positions after 16383, so a 20 000 word
segment cannot be indexed as a single vector: phrase predicates past that
point silently disappear.  Instead every segment is split into bounded,
overlapping chunks.  Each chunk is small enough that all of its positions are
kept, and the overlap guarantees that a phrase sitting on a chunk boundary is
still complete inside at least one neighbouring chunk.

Chunks are only used to *select* candidate rows through the GIN index.  Exact
hits are enumerated in Python from the chunk bodies, so no hit is ever missed
because of positional truncation, and no full-transcript scan is needed to
repair the index.
"""

from itertools import accumulate

from .inputs import Cue, Segment

MAX_LONG_WORDS = 20_000
CHUNK_WORDS = 512
CHUNK_OVERLAP = 128
MAX_SPAN = 1 + 5 * 15  # six terms, five gaps of at most fifteen words
STEP = CHUNK_WORDS - CHUNK_OVERLAP

# The overlap must outrun the largest possible phrase span, otherwise a phrase
# starting just before the end of one chunk could be cut in the next.
assert CHUNK_OVERLAP > MAX_SPAN - 1
assert STEP + MAX_SPAN - 1 <= CHUNK_WORDS


def normalize_words(text: str) -> list[str]:
    """Normalise a chunk of transcript to lowercase ASCII words."""
    return [word.casefold() for word in text.split()]


def positions_in(words: list[str], terms: list[str], distances: list[int]) -> list[list[int]]:
    """Enumerate every ordered occurrence of the cue inside ``words``.

    Returned positions are one-based and relative to the first word.
    """
    query = [term.casefold() for term in terms]
    offsets = list(accumulate(distances, initial=0))
    span = offsets[-1]
    limit = len(words) - span
    if limit <= 0:
        return []
    return [
        [start + offset + 1 for offset in offsets]
        for start in range(limit)
        if all(
            words[start + offset] == term
            for offset, term in zip(offsets, query, strict=True)
        )
    ]


def find_positions(cue: Cue, segment: Segment) -> list[list[int]]:
    """Compatibility wrapper used by the short-segment calibration flow."""
    return positions_in(
        segment.transcript.casefold().split(), cue.terms, cue.distances
    )


def conjunction(terms: list[str]) -> str:
    """Boolean tsquery that selects every chunk possibly containing the cue.

    A required term that is absent from a chunk proves the phrase is absent, so
    this predicate can never drop a real occurrence.  Ordering and distance are
    verified exactly in Python afterwards.
    """
    return " & ".join(dict.fromkeys(term.casefold() for term in terms))


def plan_chunks(total_words: int) -> list[tuple[int, int, int]]:
    """Return ``(chunk_no, start_offset, end_offset)`` with offsets zero-based.

    ``end_offset`` is exclusive.  Consecutive chunks overlap by
    ``CHUNK_OVERLAP`` words, except the final chunk which is clipped.
    """
    if total_words <= 0:
        return []
    if total_words <= CHUNK_WORDS:
        return [(0, 0, total_words)]
    plan: list[tuple[int, int, int]] = []
    chunk_no = 0
    start = 0
    while True:
        end = min(start + CHUNK_WORDS, total_words)
        plan.append((chunk_no, start, end))
        chunk_no += 1
        if end >= total_words:
            return plan
        start += STEP


def coverage(positions: list[int], total_words: int) -> tuple[list[dict], list[dict]]:
    """Split sorted word positions into gap ranges and covered ranges."""
    gaps: list[dict] = []
    ranges: list[dict] = []
    expected = 1
    for position in positions:
        if position > expected:
            gaps.append({"start_word": expected, "end_word": position - 1,
                         "words": position - expected})
        if ranges and ranges[-1]["end_word"] == position - 1:
            ranges[-1]["end_word"] = position
        else:
            ranges.append({"start_word": position, "end_word": position})
        expected = position + 1
    if expected <= total_words:
        gaps.append({"start_word": expected, "end_word": total_words,
                     "words": total_words - expected + 1})
    return gaps, ranges
