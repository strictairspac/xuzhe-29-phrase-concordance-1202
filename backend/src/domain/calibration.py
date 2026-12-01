from itertools import accumulate

from .inputs import Cue, Segment


def find_positions(cue: Cue, segment: Segment) -> list[list[int]]:
    words = segment.transcript.casefold().split()
    query = [term.casefold() for term in cue.terms]
    offsets = list(accumulate(cue.distances, initial=0))
    starts = range(len(words) - offsets[-1])
    return [
        [start + offset + 1 for offset in offsets]
        for start in starts
        if all(words[start + offset] == term for offset, term in zip(offsets, query, strict=True))
    ]
