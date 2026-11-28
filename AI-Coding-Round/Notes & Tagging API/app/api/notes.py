from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response

from app.api.request_checks import CheckedBodyRoute
from app.api.schemas import CreateNoteRequest, NoteResponse, UpdateTagsRequest
from app.services.note_service import NoteService

router = APIRouter(route_class=CheckedBodyRoute)


def get_note_service(request: Request) -> NoteService:
    return request.app.state.note_service


@router.post("/notes", status_code=201)
def create_note(
    body: CreateNoteRequest,
    response: Response,
    service: Annotated[NoteService, Depends(get_note_service)],
    idempotency_key: Annotated[str | None, Header()] = None,
) -> NoteResponse:
    result = service.create_note(
        customer_id=body.customer_id,
        author_id=body.author_id,
        note=body.note,
        tags=body.tags,
        idempotency_key=idempotency_key,
    )
    response.headers["Location"] = f"/notes/{result.note.external_id}"
    return NoteResponse.from_note(result)


@router.get("/notes/{note_id}")
def get_note(
    note_id: str,
    service: Annotated[NoteService, Depends(get_note_service)],
) -> NoteResponse:
    return NoteResponse.from_note(service.get_note(note_id))


@router.patch("/notes/{note_id}")
def update_tags(
    note_id: str,
    body: UpdateTagsRequest,
    service: Annotated[NoteService, Depends(get_note_service)],
) -> NoteResponse:
    result = service.update_tags(note_id=note_id, tags=body.tags, version=body.version)
    return NoteResponse.from_note(result)
