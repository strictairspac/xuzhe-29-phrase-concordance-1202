from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


Code = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_-]{0,31}$")]
Word = Annotated[str, Field(pattern=r"^[A-Za-z]{1,35}$")]
Distance = Annotated[int, Field(ge=1, le=15)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Segment(Record):
    episode: Code
    ordinal: int = Field(ge=1, le=10000)
    speaker: Code
    start_ms: int = Field(ge=0, le=86_400_000)
    end_ms: int = Field(ge=1, le=86_400_000)
    transcript: str = Field(
        min_length=1, max_length=3600,
        pattern=r"^[A-Za-z]{1,35}( +[A-Za-z]{1,35})*$",
    )

    @model_validator(mode="after")
    def check_bounds(self) -> "Segment":
        if self.end_ms <= self.start_ms:
            raise ValueError("口播段落结束时间必须晚于起点")
        if len(self.transcript.split()) > 180:
            raise ValueError("每段口播最多包含 180 个词")
        return self


class Cue(Record):
    code: Code
    terms: list[Word] = Field(min_length=2, max_length=6)
    distances: list[Distance] = Field(min_length=1, max_length=5)
    episode: Code | None = None

    @model_validator(mode="after")
    def check_distances(self) -> "Cue":
        if len(self.distances) != len(self.terms) - 1:
            raise ValueError("每对相邻提示词都需要指定一个位置差")
        return self


class Payload(Record):
    segments: list[Segment] = Field(max_length=240)
    cues: list[Cue] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_session(self) -> "Payload":
        if len({cue.code for cue in self.cues}) != len(self.cues):
            raise ValueError("检索提示编号必须唯一")
        known = set()
        previous_ends = {}
        for segment in sorted(self.segments, key=lambda row: (row.episode, row.ordinal)):
            key = segment.episode, segment.ordinal
            if key in known:
                raise ValueError("每集段落编号必须唯一")
            if segment.start_ms < previous_ends.get(segment.episode, 0):
                raise ValueError("同集段落必须按编号递增，并且时间范围不得重叠")
            known.add(key)
            previous_ends[segment.episode] = segment.end_ms
        return self
