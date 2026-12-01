from .inputs import Segment


def clip(segment: Segment, positions: list[list[int]]) -> dict:
    return {
        "episode": segment.episode,
        "ordinal": segment.ordinal,
        "speaker": segment.speaker,
        "start_ms": segment.start_ms,
        "end_ms": segment.end_ms,
        "word_positions": positions,
        "transcript": segment.transcript,
    }


def references(keys: set[tuple[str, int]]) -> list[dict]:
    return [{"episode": episode, "ordinal": ordinal} for episode, ordinal in sorted(keys)]
