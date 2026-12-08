from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from typing import Optional

import random
import json
import threading
import time

class ErrorType(Enum):
    TIMEOUT = "TIMEOUT"
    CONNECTION_ERROR = "CONNECTION_ERROR"
    TOO_MANY_REQUESTS = "429_TOO_MANY_REQUESTS"
    OUTAGE = "5XX_OUTAGE"
    CREDITS_EXHAUSTED = "CREDITS_EXHAUSTED"
    AUTH_INVALID = "AUTH_INVALID"
    CONTEXT_SIZE_EXCEEDED = "CONTEXT_SIZE_EXCEEDED"
    BAD_REQUEST = "400_BAD_REQUEST"
    INTERNAL_SERVER_ERROR = "INTERNAL_SERVER_ERROR"


class ProviderError(Exception):
    """Raised by every provider (and by the circuit breaker) when a call fails."""

    def __init__(self, error_type: ErrorType, message: str = "", retry_after_s: Optional[float] = None) -> None:
        super().__init__(f"{error_type.value}: {message}" if message else error_type.value)
        self.error_type = error_type
        self.message = message
        self.retry_after_s = retry_after_s


@dataclass
class Outcome:
    """A successful provider response. Failures are raised as ProviderError, never returned."""

    class Status(Enum):
        SUCCESS = "success"

    @dataclass
    class OutcomeData:

        message: Optional[str] = None
        tool_calls: Optional[list] = None
        provider_name: Optional[str] = None

    status: Status
    data: OutcomeData


# Provider Interface
class Provider(ABC):
    """
    Every provider has a `name` and a `max_context_tokens`, and either returns a
    successful Outcome or raises ProviderError.
    """

    name: str
    max_context_tokens: int

    @abstractmethod
    def call(self, request_id: str, body: dict, timeout_s: Optional[float] = None, allow_shed: bool = True) -> Outcome:
        """
        `allow_shed` only matters to wrappers that shed traffic (the circuit breaker);
        plain providers ignore it.
        """
        pass

    @abstractmethod
    def parseBody(self, body: dict):
        """
        Transforms the generic body to provider specific request body
        """
        pass

    @abstractmethod
    def parseResponse(self, response: dict):
        """
        Transforms provider response to Outcome, or raises ProviderError
        """
        pass


class SimulatedProvider(Provider):
    """
    Stand-in for a real provider API: fails a fixed share of calls with a random ErrorType.
    Real adapters would translate the request format and map their own errors onto ErrorType.
    """

    def __init__(self, name: str, error_percent: int, max_context_tokens: int) -> None:
        self.name = name
        self.error_percent = error_percent
        self.max_context_tokens = max_context_tokens

    def call(self, request_id: str, body: dict, timeout_s: Optional[float] = None, allow_shed: bool = True) -> Outcome:
        req_body = self.parseBody(body=body)
        response = self._call(req_body)

        return self.parseResponse(response=response)

    def _call(self, body: str) -> dict:
        is_error = random.randint(1, 100) <= self.error_percent

        if is_error:
            error = random.choice(list(ErrorType))
            return {
                "status": "failed",
                "data": {
                    "error_type": error.value,
                    "error_message": f"{self.name} API failed",
                }
            }
        else:
            return {
                "status": "success",
                "data": {
                    "message": f"Reply from {self.name} API",
                    "tool_calls": [
                        {
                            "tool_id": "Tool_123",
                            "name": "read_file",
                            "arguments": {
                                "file_name": "test.py",
                                "file_type": "py"
                            }
                        }
                    ]
                }
            }

    def parseBody(self, body: dict):
        return json.dumps(body)

    def parseResponse(self, response: dict) -> Outcome:

        data = response["data"]

        if response["status"] == "failed":
            raise ProviderError(ErrorType(data["error_type"]), data["error_message"])

        return Outcome(
            status=Outcome.Status.SUCCESS,
            data=Outcome.OutcomeData(message=data["message"], tool_calls=data["tool_calls"], provider_name=self.name)
        )


class Anthropic(SimulatedProvider):
    def __init__(self) -> None:
        super().__init__(name="anthropic", error_percent=10, max_context_tokens=200_000)


class OpenAI(SimulatedProvider):
    def __init__(self) -> None:
        super().__init__(name="openai", error_percent=30, max_context_tokens=128_000)


class Gemini(SimulatedProvider):
    def __init__(self) -> None:
        super().__init__(name="gemini", error_percent=20, max_context_tokens=1_000_000)


class FakeProvider(Provider):
    """
    Scripted provider for tests. Each call consumes the next script item:
      - None       -> success
      - ErrorType  -> raise ProviderError of that type
      - ProviderError -> raised as-is (use this to set retry_after_s)
    Once the script runs out, the last item repeats. Thread-safe: the script is consumed under a lock.
    """

    def __init__(self, name: str, script: list, max_context_tokens: int = 100_000, delay_s: float = 0) -> None:
        self.name = name
        self.max_context_tokens = max_context_tokens
        self.delay_s = delay_s
        self.calls = 0
        self._lock = threading.Lock()
        self._script = list(script) or [None]

    def set_script(self, script: list) -> None:
        with self._lock:
            self._script = list(script) or [None]

    def call(self, request_id: str, body: dict, timeout_s: Optional[float] = None, allow_shed: bool = True) -> Outcome:
        with self._lock:
            self.calls += 1
            item = self._script.pop(0) if len(self._script) > 1 else self._script[0]

        if self.delay_s:
            time.sleep(self.delay_s)

        if isinstance(item, ProviderError):
            raise item
        if isinstance(item, ErrorType):
            raise ProviderError(item, f"{self.name} scripted failure")
        return Outcome(
            status=Outcome.Status.SUCCESS,
            data=Outcome.OutcomeData(message=f"Reply from {self.name}", provider_name=self.name),
        )

    def parseBody(self, body: dict):
        return body

    def parseResponse(self, response: dict):
        return response
