SAMPLE = {
    "segments": [
        {"episode": "LX-120", "ordinal": 1, "speaker": "YAN", "start_ms": 12000,
         "end_ms": 15400, "transcript": "river watch river watch returns"},
        {"episode": "LX-120", "ordinal": 2, "speaker": "YAN", "start_ms": 16000,
         "end_ms": 18200, "transcript": "River evening watch tonight"},
        {"episode": "LX-120", "ordinal": 3, "speaker": "MI", "start_ms": 19000,
         "end_ms": 20900, "transcript": "watch river"},
        {"episode": "LX-120", "ordinal": 4, "speaker": "YAN", "start_ms": 21000,
         "end_ms": 22900, "transcript": "along the river"},
        {"episode": "LX-120", "ordinal": 5, "speaker": "YAN", "start_ms": 22900,
         "end_ms": 25200, "transcript": "watch the shore"},
        {"episode": "LX-121", "ordinal": 1, "speaker": "MI", "start_ms": 1000,
         "end_ms": 3200, "transcript": "river watch tonight"},
    ],
    "cues": [
        {"code": "OPENING", "terms": ["River", "Watch"], "distances": [1], "episode": "LX-120"},
        {"code": "EVENING", "terms": ["river", "watch", "tonight"], "distances": [2, 1], "episode": "LX-120"},
        {"code": "ALL-SHOWS", "terms": ["river", "watch"], "distances": [1]},
    ],
}

# A long-form transcript delivered as several out-of-order shards.  Total is
# 1200 words; the same opening phrase appears twice, plus a phrase that crosses
# the 512-word chunk boundary at word 512.
LONG_WORDS = [
    "harbor", "beacon", "tide", "signal", "anchor", "shore", "night", "watch",
]


def _long_tape() -> list[str]:
    words = [LONG_WORDS[index % len(LONG_WORDS)] for index in range(1200)]
    words[99:101] = ["river", "watch"]
    words[510:513] = ["river", "evening", "watch"]
    words[999:1001] = ["river", "watch"]
    return words


LONG_TAPE = _long_tape()
LONG_SAMPLE = {
    "episode": "LX-300",
    "ordinal": 1,
    "speaker": "YAN",
    "start_ms": 0,
    "end_ms": 90000,
    "word_count": len(LONG_TAPE),
    # Delivered out of order on purpose: the middle shard arrives first.
    "shards": [
        (401, LONG_TAPE[400:800]),
        (1, LONG_TAPE[0:400]),
        (801, LONG_TAPE[800:1200]),
    ],
    "search": {"terms": ["river", "watch"], "distances": [1]},
}
