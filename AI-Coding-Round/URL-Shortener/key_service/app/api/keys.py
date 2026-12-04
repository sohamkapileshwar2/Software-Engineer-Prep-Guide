from fastapi import APIRouter, Request

from app.api.schemas import KeyResponse

router = APIRouter()


# A plain function, so the blocking database call runs on a worker thread.
@router.post("/key")
def claim_key(request: Request) -> KeyResponse:
    return KeyResponse(uniqueKey=request.app.state.key_buffer.next_key())
