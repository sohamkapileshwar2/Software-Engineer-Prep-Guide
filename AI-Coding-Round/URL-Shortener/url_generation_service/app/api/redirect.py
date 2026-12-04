from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from starlette.convertors import Convertor, register_url_convertor


class ShortCodeConvertor(Convertor):
    """Matches exactly seven letters or digits, so other paths are unknown."""

    regex = "[0-9A-Za-z]{7}"

    def convert(self, value: str) -> str:
        return value

    def to_string(self, value: str) -> str:
        return value


register_url_convertor("short_code", ShortCodeConvertor())

router = APIRouter()


# A plain function, so the blocking calls run on a worker thread.
@router.get("/{short_code:short_code}")
def redirect(short_code: str, request: Request) -> RedirectResponse:
    url = request.app.state.redirect_service.resolve(short_code)
    return RedirectResponse(url.long_url, status_code=302)
