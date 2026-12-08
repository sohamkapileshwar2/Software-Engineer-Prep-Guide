# About 

This application is a LLM Router with failure handling based on custom needs

# Requirements

1. Priority List of Providers - Claude, OpenAI, Gemini in this order
2. Providers can have different types of errors - 5xx, 429, Credits exhausted, Context size exceeded. Errors fall into two categories - Provider error across requests, Provider error for that particular request
3. There should be configurable thresholds after which we would fail all requests to that provider. Provider should try and recover after a cooldown
4. There can also be threshold levels above which certain percentage of requests route to next provider in priority. For example, >5% => 10% requests go to next provider, >25% => 70% of requests go to next provider, > 40% => All requests go to next provider. Next provider can have its own rules. Current provider will try and recover after a cooldown. Max probes will be used to test the provider if its back up.
5. If a request fails all providers, we fail fast.

# Entities

## LLMRouterService

- Methods
    - callLLM : Chooses the right provider and sends request to it and return the response
        - request_body: JSON
        ```python
        {
            "messages": [
                {
                    "type": USER | AGENT | SYSTEM,
                    "content": "Some text"
                },
                ...
            ],
            "tools": [
                {
                    "tool_id" : "Tool_123",
                    "name" : "read_file",
                    "description" : "Read a file using file name and type",
                    "arguments": {
                        "file_name" : "str",
                        "file_type" : "str"
                    }
                },
                ...
            ]
        }
        ```

## Provider Interface

- Methods
    - call => Outcome | Error : Makes the actual API call to provider
    - makeBody : Takes in request JSON format from LLM Router Service and converts to appropriate request body for that provider
    - parseResponse => Outcome | Error

- Three Implementations one for each provider


## Outcome DTO / dataclass

```python
{
    "status": "Success",
    "data": {
        "message" : "LLM response message",
        "tool_call" : [
            {
                "tool_id": "Tool_123",
                "name": "read_file",
                "arguments": {
                    "file_name" : "test.py",
                    "file_type" : "py"
                }
            },
            ...
        ]
    }
}
```

## Error DTO / dataclass

```python
{
    "status": "Failed",
    "error_type": 429_TOO_MANY_REQUESTS | 5XX_OUTAGE | CREDITS_EXHAUSTED | CONTEXT_SIZE_EXCEEDED,
    "error_message": "Too many requests",
    "error_data": {
        "retry_after": "19-10-2026T09:12:24+00:00"
    }
}
```

## Circuit Breaker For Provider Interface

Takes in an instance of Provider interface as a dependency
Some errors will be recorded to calculate error rate. Some errors should directly trip the circuit. This could be handled in Trip Policy or Circuit breaker.

- Method
    - call : If circuit is closed then make the call of the provider interface. If open/half_open then let max probes in.

- State
    - provider : ProviderInterface
    - trip_policy : TripPolicy
    - max_probes : int
    - status : CLOSED | OPEN | HALF_OPEN

## Trip Policy Interface

- Methods
    - record_error
    - record_success
    - shed_percentage
