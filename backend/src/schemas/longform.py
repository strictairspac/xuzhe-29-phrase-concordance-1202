from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domain.inputs import Code, Distance, Word
from src.domain.longform import MAX_LONG_WORDS


class TranscriptRegister(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    episode: Code
    ordinal: int = Field(ge=1, le=10_000)
    speaker: Code
    start_ms: int = Field(ge=0, le=86_400_000)
    end_ms: int = Field(ge=1, le=86_400_000)
    word_count: int = Field(ge=1, le=MAX_LONG_WORDS)

    @model_validator(mode="after")
    def check_bounds(self) -> "TranscriptRegister":
        if self.end_ms <= self.start_ms:
            raise ValueError("口播段落结束时间必须晚于起点")
        return self


class ShardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    start_word: int = Field(ge=1, le=MAX_LONG_WORDS)
    transcript: str = Field(
        min_length=1,
        pattern=r"^[A-Za-z]{1,35}( +[A-Za-z]{1,35})*$",
    )


class TranscriptSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    terms: list[Word] = Field(min_length=2, max_length=6)
    distances: list[Distance] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def check_distances(self) -> "TranscriptSearch":
        if len(self.distances) != len(self.terms) - 1:
            raise ValueError("每对相邻提示词都需要指定一个位置差")
        return self
