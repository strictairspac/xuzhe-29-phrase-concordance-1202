from sqlalchemy import Engine
from sqlalchemy.engine import Connection

from .calibration import find_positions
from .catalog import install
from .handoff import clip, references
from .inputs import Cue, Payload, Segment
from .postgres_search import explain_gin, match
from .query import query_parameters


def reconcile(connection: Connection, segments: dict[tuple[str, int], Segment], cue: Cue) -> dict:
    keywords, phrase = query_parameters(cue)
    candidates = match(connection, keywords, cue.episode)
    exact = match(connection, phrase, cue.episode)
    positions = {
        key: occurrences
        for key, segment in segments.items()
        if cue.episode is None or segment.episode == cue.episode
        if (occurrences := find_positions(cue, segment))
    }
    agreed = exact & positions.keys()
    return {
        "cue": cue.code,
        "terms": cue.terms,
        "distances": cue.distances,
        "episode_filter": cue.episode,
        "candidate_count": len(candidates),
        "postgres_match_count": len(exact),
        "false_keyword_candidates": references(candidates - exact),
        "calibration": {
            "python_match_count": len(positions),
            "postgres_only": references(exact - positions.keys()),
            "python_only": references(positions.keys() - exact),
            "agrees": exact == positions.keys(),
        },
        "clips": [clip(segments[key], positions[key]) for key in sorted(agreed)],
        "gin_plan": explain_gin(connection, phrase),
    }


def compute(payload: Payload, db: Engine) -> dict:
    segments = {(segment.episode, segment.ordinal): segment for segment in payload.segments}
    with db.begin() as connection:
        install(connection, payload.segments)
        reports = [reconcile(connection, segments, cue) for cue in payload.cues]
    return {
        "segment_count": len(segments),
        "reports": reports,
        "ready_for_editing": all(report["calibration"]["agrees"] for report in reports),
    }
