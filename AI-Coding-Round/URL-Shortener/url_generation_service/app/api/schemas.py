from pydantic import BaseModel, ConfigDict


class CreateUrlRequest(BaseModel):
    # Strict, so a number is not turned into a string.
    model_config = ConfigDict(extra="forbid", strict=True)

    longUrl: str


class CreateUrlResponse(BaseModel):
    userId: int
    longUrl: str
    shortUrl: str
    createdAt: str


class UrlItem(BaseModel):
    longUrl: str
    shortUrl: str
    createdAt: str


class UrlListResponse(BaseModel):
    urls: list[UrlItem]
