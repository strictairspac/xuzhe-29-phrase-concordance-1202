"""Errors shared by the long-form transcript feature."""


class TranscriptError(Exception):
    """Base class so routes can map one family of failures."""


class TranscriptNotFound(TranscriptError):
    pass


class TranscriptConflict(TranscriptError):
    """A shard or registration clashes with stored data; nothing was written."""

    def __init__(self, message: str, conflicts: list[dict] | None = None):
        super().__init__(message)
        self.conflicts = conflicts or []


class CoverageIncomplete(TranscriptError):
    """The transcript still has gaps, so it cannot be indexed or searched."""

    def __init__(self, message: str, gaps: list[dict]):
        super().__init__(message)
        self.gaps = gaps


class IndexNotBuilt(TranscriptError):
    """The transcript is complete but its search index has not been built."""
