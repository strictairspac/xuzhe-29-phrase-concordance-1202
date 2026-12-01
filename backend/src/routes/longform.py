from fastapi import APIRouter, Depends, HTTPException, Query, Response

from src.domain.errors import (
    CoverageIncomplete, IndexNotBuilt, TranscriptConflict, TranscriptNotFound,
)
from src.repositories import longform
from src.schemas.longform import ShardCreate, TranscriptRegister, TranscriptSearch
from src.security.access import Actor, actor, can_write
from src.services.evidence import make_longform_export
from src.services.profile import describe as describe_profile


router = APIRouter(prefix="/api/transcripts", tags=["transcripts"])
search_router = APIRouter(prefix="/api/transcript-searches", tags=["transcripts"])


def _guard(call):
    try:
        return call()
    except TranscriptNotFound as error:
        raise HTTPException(404, str(error)) from error
    except TranscriptConflict as error:
        raise HTTPException(409, {"message": str(error), "conflicts": error.conflicts}) from error
    except CoverageIncomplete as error:
        raise HTTPException(
            409, {"message": str(error), "gaps": error.gaps, "state": "incomplete"}
        ) from error
    except IndexNotBuilt as error:
        raise HTTPException(
            409, {"message": str(error), "state": "not_indexed"}
        ) from error


@router.get("", dependencies=[Depends(actor)])
def index(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": longform.list_transcripts(limit, offset), "limit": limit, "offset": offset}


@router.post("", status_code=201)
def register(body: TranscriptRegister, current: Actor = Depends(can_write)):
    return _guard(lambda: longform.register(
        body.episode, body.ordinal, body.speaker, body.start_ms, body.end_ms,
        body.word_count, current.email,
    ))


@router.get("/{episode}/{ordinal}", dependencies=[Depends(actor)])
def detail(episode: str, ordinal: int):
    return _guard(lambda: longform.get(episode, ordinal))


@router.post("/{episode}/{ordinal}/shards", status_code=201)
def add_shard(episode: str, ordinal: int, body: ShardCreate,
              current: Actor = Depends(can_write)):
    try:
        return _guard(lambda: longform.add_shard(
            episode, ordinal, body.start_word, body.transcript, current.email,
        ))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/{episode}/{ordinal}/index", status_code=201)
def build_index(episode: str, ordinal: int, current: Actor = Depends(can_write)):
    return _guard(lambda: longform.build_index(episode, ordinal, current.email))


@router.post("/{episode}/{ordinal}/searches", status_code=201)
def search(episode: str, ordinal: int, body: TranscriptSearch,
           current: Actor = Depends(can_write)):
    return _guard(lambda: longform.search(
        episode, ordinal, body.terms, body.distances, current.email,
    ))


@search_router.get("/{search_id}", dependencies=[Depends(actor)])
def read_search(search_id: str):
    row = longform.get_search(search_id)
    if row is None:
        raise HTTPException(404, "Search not found")
    return row


@search_router.get("/{search_id}/export", dependencies=[Depends(actor)])
def export_search(search_id: str):
    row = longform.get_search(search_id)
    if row is None:
        raise HTTPException(404, "Search not found")
    return Response(
        make_longform_export(describe_profile(), row),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{search_id}.json"'},
    )
