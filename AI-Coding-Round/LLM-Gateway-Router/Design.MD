# About the System

This is an LLM Router Service which has to handle failovers. It connects to three providers - Claude, OpenAI, Gemini in that priority order. Assumption is this service is not distributing traffic to different providers. The providers exist as fallbacks. Another assumption is that we are not talking about different models per provider. In that case context size exceeded error should switch provider.

# Functional Requirements

- Route to different LLM Providers. Claude, OpenAI, Gemini is the priority order
- In case of failures, route API calls to different provider
- Once failures stop, recover back to using primary provider

# Capacity Estimation

- 1 million DAU. Each making 100 LLM calls per day.
- 1000 RPS
- On average each LLM calls take 30 seconds to complete
- 30K Concurrent connections

# Non-Functional Requirements

- Scale to support 1000 RPS
- High availability

# Entities

- LLM Provider (Configuration + Availability Status)
- Error (Different Error categories)

# APIs

- POST /api/v1/llm

```python

Request Body

{
   "messages" : [
        {
            "type": "system",
            "content": "You are a coding bot"
        },
        {
            "type": "user",
            "content": "Write a for loop for me"
        },
        {
            "type": "tool",
            "function": "read_file",
            "content": "for i in range(n):"
        },
    ],
    "tools": [
        {
            "tool_id": "tool_1",
            "description": "Read file Tool",
            "arguments": {
                "file_path": {
                    "type": "str",
                    "max_length": 30
                },
                "file_type": {
                    "type": "str",
                    "max_length": 10
                }
            }
        }
    ]     
}

```

```python

Respone 200

{
   "message": {
        "type": "LLM",
        "content": "Understood that my task is to write a Python For Loop"
    },
    "tool_calls": [
        {
            "tool_id": "tool_1",
            "arguments": {
                "file_path": "/Users/test.py",
                "file_type": "py"
            }
        }
    ]     
}

```


# High Level Design

# Low Level Components

- LLM Provider Interface
1. make_call method which calls the LLM provider
2. healthcheck method to call the healthcheck endpoint of LLM provider\
3. status (ACTIVE, ERROR), reason (error reason code)

- Use Strategy pattern in Service Layer to decide which provider to use
- Provider State in Redis contains its status. If error then reason, scheduled time to be picked by background worker to recheck
- Redis also stores sliding window buckets to track requests, errors in that sliding window

## Request Flow

- Agent makes a call to LLM Router Service
- Router service makes a call to Redis to fetch provider states for all providers
- Provider State also maintains a percentage number which determines whether to use that provider despite it being active
- Random number generation between 0-100 can be used to determine whether to use that provider
- If success response is received, increments request count for that provider for that sliding window bucket based on timestamp minute mark. (Assume 60 - 1 min buckets)
- If failure is received, increments failure count for appropriate error for that sliding window bucket for that provider.
- Checks if failure crosses threshold. Threshold could be percentage based/count based etc.
- If failure crosses threshold, updates provider state to that error with a scheduled time for the background job to pick it up. Switches provider for the service layer and reruns the request.
- If failure hasnt crossed threshold, then we simply return error to the client as switch should only happen if threshold is crossed.
- In case of failures which are specific to request (context size exceeded), post incrementing failure count in Redis, the provider is switched only for that particular request.