from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.schemas import SearchResponse
from app.services.search_service import SearchService

router = APIRouter()


def get_search_service(request: Request) -> SearchService:
    return request.app.state.search_service


@router.get("/search/")
def search_notes(
    service: Annotated[SearchService, Depends(get_search_service)],
    customer_id: str | None = None,
    tag: Annotated[list[str] | None, Query()] = None,
    limit: str | None = None,
    cursor: str | None = None,
) -> SearchResponse:
    page = service.search(customer_id=customer_id, tags=tag or [], limit=limit, cursor=cursor)
    return SearchResponse.from_page(page)
