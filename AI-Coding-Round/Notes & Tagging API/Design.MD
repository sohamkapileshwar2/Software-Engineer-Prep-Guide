
# About the Service

## Tagging
Users would come and enter notes about customers in order to enrich their experience. 
Notes would be free form text. Optional tags. Tags are keywords. But Tags are also free form text.
Multiple notes can be added for a customer

Users can also update tags for a customer note.

## Searching
Users would come and search notes using tags.
Multiple tags means all must match

# Functional Requirements

- Users should be able to add notes for a customer ID
- Users should be able to pass an optional list of tags
- Users should be able to update tags for a customer ID, Note ID
- Users should be able to search notes using tags for one/across customers

# Non-Functional Requirements

- Scale to 1 million customers
- 10 notes per customer = 10 million notes
- 50 tags per note on average (maximum 100) = 500 million note-tag mappings
- 20:1 Read Write ratio
- Tag up to 30 characters, note up to 500 characters
- 100 RPS, 5 WPS
- Consistency
    - Reads served from Postgres (single note, customer scoped search) reflect the latest write, so users can read their own writes
    - Search across customers is served from Elasticsearch and may be stale. Staleness budget is 1 second
- Latency (p99): TBD
- Availability: TBD
- Peak load: TBD
- Growth: TBD

# Entities

- Customer (id, first_name, last_name, email)
- Note (id, customer_id, author_id, note, version, idempotency_key)
- Tag (id, value)
- NoteTag (note_id, tag_id, customer_id)

Each Model has its own created_at, last_modified_at

- Note IDs are globally unique. The API exposes `Note.id` as `note_id`
- `Note.version` starts at 1 and increases on every tag update
- `Note.idempotency_key` is optional and unique
- `Tag.value` is stored normalized and is unique. A tag is shared across notes
- `NoteTag` records which tags belong to which note. `customer_id` is copied from the note

## Constraints and Indexes

| Table | Constraint / Index | Purpose |
| --- | --- | --- |
| notes | unique (idempotency_key) | Prevent duplicate creation |
| notes | index (customer_id, created_at DESC, id DESC) | List notes of a customer |
| notes | index (created_at DESC, id DESC) | List all notes |
| tags | unique (value) | One row per tag value |
| note_tags | primary key (note_id, tag_id) | No duplicate tag on a note |
| note_tags | index (customer_id, tag_id, note_id) | Tag search within a customer |
| note_tags | index (tag_id, note_id) | Find notes by tag |

# Validation Rules

## Note
- Leading and trailing whitespace is trimmed, and the trimmed value is stored
- Note must be non-empty after trim
- Maximum length = 500 characters
- Null and control characters (other than newline and tab) are rejected

## Tags
- Normalization: Unicode NFC, trim, collapse inner whitespace to a single space, case-fold
- Tags are deduped after normalization
- A tag that is empty after normalization is rejected
- Maximum tag count = 100
- Maximum tag length = 30 characters
- `[]` is valid
- Search tags go through the same normalizer as writes

## Types and Request Body
- IDs must be integers
- Every tag must be a string
- `tags: null` is rejected
- Unknown fields are rejected
- Maximum request body size = 64 KB
- Request body must be `application/json`

# APIs

## Note Shape

Every API returns a note in the same shape.

```python
{
    note_id: 1,
    customer_id: 123,
    author_id: 45,
    note: "Hello World this is my first note",
    tags: ["first", "hello world"],
    version: 1,
    created_at: "2026-01-15T10:30:00Z",
    last_modified_at: "2026-01-15T10:30:00Z"
}
```

1. /notes POST

```python
- Optional header: Idempotency-Key (UUID)
- tags is optional. Missing means []
- Unknown customer_id returns 404

Request
Idempotency-Key: 7f9c2b1e-4a6d-4f0e-9c3a-2d8b5e1a6f42
{
    customer_id: 123,
    author_id: 45,
    note: "Hello World this is my first note",
    tags: ["first", "hello world"]
}
```

```python
Response - 201 Created
Location: /notes/1
{
    note_id: 1,
    customer_id: 123,
    author_id: 45,
    note: "Hello World this is my first note",
    tags: ["first", "hello world"],
    version: 1,
    created_at: "2026-01-15T10:30:00Z",
    last_modified_at: "2026-01-15T10:30:00Z"
}
```

**Idempotency**

- The client generates one key per create action and reuses it on every retry
- The key is stored on the note, protected by a unique index
- If the key matches an existing note, that note is returned and nothing new is created
- Concurrent requests with the same key are resolved by the unique index. Insert first (`ON CONFLICT DO NOTHING`), do not check then insert
- A key that is not a valid UUID returns 400
- Without the header there is no duplicate protection

2. /notes/{id} PATCH

```python
- Replaces all tags of the note. Old mappings are deleted and new ones created
- [] clears all tags
- tags and version are required
- version must match the current version of the note, otherwise 409
- Unknown note_id returns 404

Request
{
    tags: ["second", "test"],
    version: 1
}
```

```python
Response - 200 Success
{
    note_id: 1,
    customer_id: 123,
    author_id: 45,
    note: "Hello World this is my first note",
    tags: ["second", "test"],
    version: 2,
    created_at: "2026-01-15T10:30:00Z",
    last_modified_at: "2026-01-15T11:00:00Z"
}
```

**Concurrency control**

Optimistic locking on `Note.version`. A stale write is rejected with 409. The client reads the note again and retries.

2. /search/?customer_id=123&tag=second&tag=test&limit=2&cursor=100 GET

```python
Request

```

| Parameter | Required | Rules |
| --- | --- | --- |
| customer_id | No | Unknown customer returns 404 |
| tag | No | Repeat for multiple tags (`tag=a&tag=b`). Values are URL encoded. All must match. Maximum 50 |
| limit | No | Default 10, maximum 100. Invalid value returns 400 |
| cursor | No | Note ID the page starts from (inclusive). Invalid value returns 400 |

| Filters given | Result | Served from |
| --- | --- | --- |
| customer_id and tags | Notes of that customer matching all tags | Postgres |
| customer_id only | All notes of that customer | Postgres |
| tags only | Notes across customers matching all tags | Elasticsearch |
| none | All notes | Elasticsearch |

```python
Response - 200 Success
{
    has_more: True,
    next_cursor: 98,
    data: [
        {
            note_id: 100,
            customer_id: 123,
            author_id: 45,
            note: "Hello World this is my first note",
            tags: ["second", "test"],
            version: 1,
            created_at: "2026-01-15T10:30:00Z",
            last_modified_at: "2026-01-15T10:30:00Z"
        },
        {
            note_id: 99,
            customer_id: 123,
            author_id: 45,
            note: "Hello World this is my second note",
            tags: ["second", "test"],
            version: 3,
            created_at: "2026-01-15T10:20:00Z",
            last_modified_at: "2026-01-15T10:45:00Z"
        }
    ]
}
```

**Pagination**

- Sort order is `created_at DESC, id DESC`
- The cursor is inclusive. `cursor=100` starts the page from note ID 100 and continues in sort order
- The cursor note only marks a position. It does not need to still match the filters
- Fetch `limit + 1` notes. If the extra note exists, `has_more` is true and `next_cursor` is its note ID. It is not returned in `data`
- On the last page `has_more` is false and `next_cursor` is null
- No matches returns 200 with an empty `data` list
- Notes created while paging sort before the cursor and are seen only when the search restarts from the first page
- A tag update can move a note into or out of the results between pages

3. /notes/{id} GET

```python
- Served from Postgres
- Unknown note_id returns 404
```

```python
Response - 200 Success
{
    note_id: 1,
    customer_id: 123,
    author_id: 45,
    note: "Hello World this is my first note",
    tags: ["second", "test"],
    version: 2,
    created_at: "2026-01-15T10:30:00Z",
    last_modified_at: "2026-01-15T11:00:00Z"
}
```

## Errors

All errors use one envelope.

```python
{
    error: {
        code: "VALIDATION_ERROR",
        message: "Request validation failed",
        details: [
            { field: "tags[0]", message: "Tag must not be empty" }
        ]
    }
}
```

`details` is an empty list when the error is not tied to a field.

| Status | Code | When |
| --- | --- | --- |
| 400 | VALIDATION_ERROR | Malformed JSON, or invalid field, query parameter or header |
| 404 | NOT_FOUND | Unknown customer or note |
| 409 | VERSION_CONFLICT | Stale version on tag update |
| 413 | PAYLOAD_TOO_LARGE | Request body over 64 KB |
| 415 | UNSUPPORTED_MEDIA_TYPE | Request body is not JSON |
| 500 | INTERNAL_ERROR | Unexpected failure |

# Data Access

## Transactions

Note creation and tag replacement are each atomic. A tag change also updates `version` and `last_modified_at`.

Create note:

```sql
BEGIN;
INSERT INTO notes (customer_id, author_id, note, version, idempotency_key, created_at, last_modified_at)
VALUES (:customer_id, :author_id, :note, 1, :idempotency_key, :now, :now)
ON CONFLICT (idempotency_key) DO NOTHING
RETURNING id;
-- No row returned: the key already exists. Return that note.
INSERT INTO tags (value, created_at, last_modified_at) VALUES ...
ON CONFLICT (value) DO NOTHING;
INSERT INTO note_tags (note_id, tag_id, customer_id, created_at, last_modified_at) ...;
COMMIT;
```

Replace tags:

```sql
BEGIN;
UPDATE notes SET version = version + 1, last_modified_at = :now
WHERE id = :note_id AND version = :version;
-- No row updated: roll back. Return 404 if the note does not exist, else 409.
DELETE FROM note_tags WHERE note_id = :note_id;
INSERT INTO tags (value, created_at, last_modified_at) VALUES ...
ON CONFLICT (value) DO NOTHING;
INSERT INTO note_tags (note_id, tag_id, customer_id, created_at, last_modified_at) ...;
COMMIT;
```

## Customer Scoped Search (Postgres)

A customer has a limited number of notes (in the order of 100), so the query only looks at that customer's notes.

Step 1: select the note IDs of the page. All tags must match, and the limit applies to notes.

```sql
SELECT n.id
FROM note_tags nt
JOIN tags t ON t.id = nt.tag_id
JOIN notes n ON n.id = nt.note_id
WHERE nt.customer_id = :customer_id
  AND t.value = ANY(:tags)
  -- only when a cursor is given
  AND (n.created_at, n.id) <= (SELECT created_at, id FROM notes WHERE id = :cursor)
GROUP BY n.id, n.created_at
HAVING COUNT(*) = :tag_count
ORDER BY n.created_at DESC, n.id DESC
LIMIT :limit_plus_one;
```

Without tags, select from `notes` by `customer_id` with the same cursor, order and limit.

Step 2: load those notes and all of their tags in one batch.

# Test Plan

- All-match: a note with only some of the searched tags is not returned
- Normalization: case, whitespace and Unicode variants resolve to one tag, on both write and search
- Pagination boundaries: no results, fewer than limit, exactly limit, limit + 1, identical `created_at` across a page boundary
- Concurrent update: two updates with the same version, one succeeds and the other gets 409
- Idempotency: concurrent creates with the same key store one note

# Open Decisions

- Code layering. Proposal to review: handler, service and repository interface, with injected clock and ID generator

# High Level Design

![HLD](./static/HLD.png)

The diagram shows the initial simplistic model. Where it differs on data model, queries or read routing, the text above applies.
