import json
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select

from src.config import DEMO_PASSWORD, PROJECT
from src.constants import Role
from src.database import engine
from src.domain.fixtures import LONG_SAMPLE, SAMPLE
from src.domain.inputs import Payload
from src.encoding import checksum, now_ms
from src.models import inputs, transcripts, users
from src.repositories import longform
from src.repositories.seed import insert_if_missing
from src.security.passwords import hash_password

LONG_OWNER = "admin@demo.local"


def seed() -> dict:
    parsed = Payload.model_validate(SAMPLE).model_dump(mode="json")
    with engine.begin() as connection:
        for role in Role:
            email = f"{role}@demo.local"
            if connection.execute(select(users.c.email).where(users.c.email == email)).first() is None:
                insert_if_missing(connection, users, {
                    "email": email, "role": role, "password_hash": hash_password(DEMO_PASSWORD),
                }, "email")
        demo_id = str(uuid5(NAMESPACE_URL, f"{PROJECT}/demo"))
        insert_if_missing(connection, inputs, {
            "id": demo_id, "label": "交班样本", "owner": LONG_OWNER,
            "checksum": checksum(parsed), "payload": parsed, "is_demo": True, "created_at_ms": now_ms(),
        }, "id")
    # Long-form demo runs through the repository's own transactions, so it must
    # not sit inside the batch-insert transaction above.
    long_id = seed_long_transcript()
    with engine.connect() as connection:
        return {
            "users": connection.scalar(select(func.count()).select_from(users)),
            "batches": connection.scalar(select(func.count()).select_from(inputs)),
            "long_transcripts": connection.scalar(select(func.count()).select_from(transcripts)),
            "sample_id": demo_id,
            "long_sample": {"episode": LONG_SAMPLE["episode"], "ordinal": LONG_SAMPLE["ordinal"],
                            "id": long_id},
        }


def seed_long_transcript() -> str:
    """Install the demo long-form transcript out of shard order.

    Uses the public repository API so the demo flows through exactly the same
    coverage, conflict and indexing logic as real supplements.
    """
    episode, ordinal = LONG_SAMPLE["episode"], LONG_SAMPLE["ordinal"]
    with engine.connect() as connection:
        already = connection.execute(
            select(transcripts.c.id).where(
                transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
            )
        ).scalar_one_or_none()
    if already:
        return already
    longform.register(
        episode, ordinal, LONG_SAMPLE["speaker"], LONG_SAMPLE["start_ms"],
        LONG_SAMPLE["end_ms"], LONG_SAMPLE["word_count"], LONG_OWNER,
    )
    for start_word, words in LONG_SAMPLE["shards"]:
        longform.add_shard(episode, ordinal, start_word, " ".join(words), LONG_OWNER)
    longform.build_index(episode, ordinal, LONG_OWNER)
    with engine.connect() as connection:
        return connection.execute(
            select(transcripts.c.id).where(
                transcripts.c.episode == episode, transcripts.c.ordinal == ordinal
            )
        ).scalar_one()


if __name__ == "__main__":
    print(json.dumps(seed(), ensure_ascii=False))
