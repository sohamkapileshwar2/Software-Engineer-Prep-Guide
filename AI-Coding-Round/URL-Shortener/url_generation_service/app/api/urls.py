import re
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request

from app.api.schemas import CreateUrlRequest, CreateUrlResponse
from app.errors import InvalidRequest

USER_ID_PATTERN = re.compile(r"[0-9]{1,19}")
MAX_USER_ID = 2**63 - 1  # The column is a signed 64 bit integer.

router = APIRouter(prefix="/api")


def require_user_id(x_user_id: Annotated[str | None, Header()] = None) -> int:
    """Read the user ID that the API gateway sets."""
    if x_user_id is None or not USER_ID_PATTERN.fullmatch(x_user_id) or int(x_user_id) > MAX_USER_ID:
        raise InvalidRequest("The X-User-Id header must be a non-negative integer")
    return int(x_user_id)


# A plain function, so the blocking calls run on a worker thread.
@router.post("/url", status_code=201)
def create_url(
    body: CreateUrlRequest,
    user_id: Annotated[int, Depends(require_user_id)],
    request: Request,
) -> CreateUrlResponse:
    url = request.app.state.url_service.create(user_id, body.longUrl)
    return CreateUrlResponse(
        userId=url.created_by,
        longUrl=url.long_url,
        shortUrl=f"{request.app.state.base_url}/{url.short_code}",
        createdAt=url.created_at.isoformat(sep=" ", timespec="milliseconds"),
    )
