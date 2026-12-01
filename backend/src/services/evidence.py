from src.encoding import canonical, checksum


def make_export(profile: dict, run: dict) -> str:
    return canonical({
        "project": profile["project"], "direction": profile["direction"],
        "run_id": run["id"], "input_id": run["input_id"], "checksum": run["checksum"],
        "evidence": run["evidence"],
    })


def make_longform_export(profile: dict, row: dict) -> str:
    return canonical({
        "project": profile["project"], "direction": profile["direction"],
        "search_id": row["id"], "episode": row["episode"], "ordinal": row["ordinal"],
        "request": row["request"], "checksum": checksum(row["evidence"]),
        "evidence": row["evidence"],
    })
