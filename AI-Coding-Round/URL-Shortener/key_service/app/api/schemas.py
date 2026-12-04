from pydantic import BaseModel


class KeyResponse(BaseModel):
    uniqueKey: str
