from sqlalchemy import text
from sqlalchemy.engine import Connection

from .catalog import INDEX_NAME


SegmentKey = tuple[str, int]
SEARCH = """
SELECT episode, ordinal FROM transcript_segments
WHERE tokens @@ CAST(:query AS tsquery)
"""
EPISODE_FILTER = "AND (CAST(:episode AS varchar) IS NULL OR episode = CAST(:episode AS varchar))"


def match(connection: Connection, query: str, episode: str | None) -> set[SegmentKey]:
    rows = connection.execute(text(SEARCH + EPISODE_FILTER), {"query": query, "episode": episode})
    return {(row.episode, row.ordinal) for row in rows}


def collect_nodes(node: dict) -> list[dict]:
    return [
        node,
        *(descendant for child in node.get("Plans", []) for descendant in collect_nodes(child)),
    ]


def explain_gin(connection: Connection, query: str) -> dict:
    original = connection.scalar(text("SHOW enable_seqscan"))
    connection.execute(text("SET LOCAL enable_seqscan = off"))
    plan = connection.scalar(text("EXPLAIN (FORMAT JSON) " + SEARCH), {"query": query})
    connection.execute(text("SELECT set_config('enable_seqscan', :original, true)"), {"original": original})
    nodes = collect_nodes(plan[0]["Plan"])
    return {
        "scope": "phrase_predicate",
        "node_types": [node["Node Type"] for node in nodes],
        "uses_gin": any(node.get("Index Name") == INDEX_NAME for node in nodes),
    }
