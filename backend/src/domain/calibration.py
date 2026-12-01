from .inputs import Cue, Segment
from .longform import positions_in


def find_positions(cue: Cue, segment: Segment) -> list[list[int]]:
    return positions_in(segment.transcript.casefold().split(), cue.terms, cue.distances)
