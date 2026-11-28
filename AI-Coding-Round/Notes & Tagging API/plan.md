# Implementation Plan: Notes & Tagging API

Based on [Design.MD](./Design.MD).

## Scope

- No database and no Elasticsearch. Each sits behind an interface with an in-memory implementation.
- Layering as proposed in the design: handler → service → repository interface, with an injected ID generator.
- Python, FastAPI, pytest.
- Common functionality is added in the first slice that needs it.

## Changes from the design

- **External IDs:** every model (`Customer`, `Note`, `Tag`, `NoteTag`) has an `external_id` as its primary key. It is a Snowflake ID, stored and returned as a string.
- `note_id`, `customer_id`, `next_cursor`, path IDs and `cursor` are therefore strings of digits, not integers. `author_id` has no model and stays an integer.
- `id DESC` ordering compares external IDs by numeric value, not as text.
- **Time:** code calls `datetime.now(timezone.utc)` directly. There is no injected clock; tests freeze time with the `time-machine` library.
- **Tags:** Unicode NFC normalization is out of scope.
- **Idempotency:** the `Idempotency-Key` header is required on `POST /notes`, not optional.
- **Customers:** owned by another service. This service stores no customers and trusts that a `customer_id` refers to a real one, so there is no 404 for an unknown customer. The `Customer` entity is kept.

All paths are relative to this project folder.

```
app/
  main.py  id_generator.py
  api/            handlers, request/response schemas, error mapping
  services/       business rules
  domain/         entities, validation, errors
  repositories/   interfaces and in-memory implementations
tests/
  unit/  integration/
```

## Slices

| Slice | Delivers |
| --- | --- |
| 1 | Project skeleton, running app, smoke test |
| 2 | Entities and in-memory structures |
| 3 | `POST /notes` |
| 4 | `GET /notes/{id}` and `PATCH /notes/{id}` |
| 5 | `GET /search/` |

Every slice ends with the full test suite passing (`pytest`). Each test is one line with an ID, so it can be kept or dropped individually.

---

## Slice 1: Project skeleton and smoke test

**Scope:** An app that starts, a health check, and a working test setup. No business endpoints.

**Files touched:** `requirements.txt`, `pytest.ini`, `app/main.py`, `app/api/health.py`, `tests/conftest.py`, `tests/integration/test_smoke.py`, `tests/integration/test_health.py`

**Changes:**
- Folder structure and dependencies.
- App factory `create_app` in `app/main.py`.
- `GET /health` returns 200 with `{"status": "ok"}`.
- pytest setup with a test client fixture.

**Verify:**
- `uvicorn app.main:create_app --factory`
- `curl -i localhost:8000/openapi.json` returns 200.
- `curl -i localhost:8000/health` returns 200 with `{"status":"ok"}`.
- `pytest`

**Tests:**
- **T1.1** The app built by the factory starts and serves `/openapi.json` with 200.
- **T1.2** `GET /health` returns 200 with `{"status": "ok"}`.

---

## Slice 2: Entities and in-memory structures

**Scope:** Domain models, ID generation and storage. No new endpoints.

**Files touched:** `requirements.txt`, `app/domain/entity.py`, `app/domain/customer.py`, `app/domain/note.py`, `app/domain/tag.py`, `app/domain/note_tag.py`, `app/id_generator.py`, `app/repositories/interfaces.py`, `app/repositories/in_memory_note_repository.py`, `app/main.py`, `tests/unit/test_id_generator.py`, `tests/unit/test_in_memory_repository.py`

**Changes:**
- One file per entity. Each imports only the shared `Entity` base, which holds `external_id`, `created_at` and `last_modified_at`:
  - `Customer`: `first_name`, `last_name`, `email`
  - `Note`: `customer_id`, `author_id`, `note`, `version`, `idempotency_key`
  - `Tag`: `value`
  - `NoteTag`: `note_id`, `tag_id`, `customer_id` (the three IDs are external IDs)
- ID generator interface returning string IDs, with a Snowflake implementation and a test double.
- Use a Snowflake library. Before adding it, check thread safety, behaviour when the clock moves backwards, and sequence exhaustion within one millisecond. One configured worker ID.
- Repository interface and in-memory implementation with basic storage: notes, tags and note-tag links.
- A tag value is stored once and shared; a note cannot hold the same tag twice.
**Verify:** `pytest tests/unit -v`

**Tests:**
- **T2.1** Concurrent ID generation yields unique strings of digits.- **T2.3** A tag value used by two notes is stored once.
- **T2.4** A note cannot hold the same tag twice.

---

## Slice 3: `POST /notes`

**Scope:** Create a note end to end: schemas, validation, service, storage, errors and idempotency.

**Files touched:** `requirements.txt`, `app/domain/validation.py`, `app/domain/errors.py`, `app/api/errors.py`, `app/api/request_checks.py`, `app/api/schemas.py`, `app/api/notes.py`, `app/services/note_service.py`, `app/repositories/interfaces.py`, `app/repositories/in_memory_note_repository.py`, `app/main.py`, `tests/unit/test_note_validation.py`, `tests/unit/test_tag_normalization.py`, `tests/integration/test_create_note.py`, `tests/integration/test_request_checks.py`, `tests/integration/test_errors.py`, `tests/integration/test_idempotency.py`

**Changes, in build order:**

1. Validation (tests first):
   - Note: trim, non-empty, maximum 500 characters, reject null and control characters except newline and tab.
   - Tags: trim, collapse inner whitespace, case-fold, dedupe, reject empty, maximum 30 characters, maximum 100 tags.
   - Notes and tags: reject unpaired surrogates.
   - Client-supplied IDs (here `customer_id`; later the note ID in the path and `cursor`): a string of digits that fits in a signed 64-bit integer.
2. Errors: the design's error envelope and status codes, with field names such as `tags[0]` and `details: []` when no field applies. Framework validation errors return 400; unexpected errors return 500 `INTERNAL_ERROR`.
3. Request checks: non-JSON content type returns 415, body over 64 KB returns 413, malformed JSON returns 400.
4. Endpoint:
   - Strict request schema: string `customer_id`, integer `author_id`, string tags, missing `tags` means `[]`, `tags: null` and unknown fields rejected.
   - Note creation is atomic: all changes are applied under one lock.
   - Returns 201, `Location: /notes/{id}` and the Note Shape.
5. Idempotency:
   - Required `Idempotency-Key` header; a missing or non-UUID value returns 400.
   - The repository inserts only if the key is unused, in the same locked operation.
   - If the key exists, return that note and create nothing.

**Verify:**
- `curl -i -X POST localhost:8000/notes -H 'Content-Type: application/json' -H "Idempotency-Key: $(uuidgen)" -d '{"customer_id":"123","author_id":45,"note":"  Hello  ","tags":["First"," hello   WORLD "]}'`
- Expect 201, note `Hello`, tags `first` and `hello world`, version 1.
- Send it twice with the same `Idempotency-Key`: both responses have the same `note_id`.
- Send `Content-Type: text/plain`, a body over 64 KB, and `{bad`: expect 415, 413 and 400.

**Tests:**

Validation
- **T3.1** A note is trimmed, and 500 characters passes while 501 fails.
- **T3.2** A whitespace-only note or tag is rejected.
- **T3.3** Null and control characters are rejected in notes, while newline and tab are accepted.
- **T3.4** Case and whitespace variants resolve to one tag.
- **T3.5** A 30-character tag passes and 31 fails.
- **T3.6** An empty tag list and 100 tags pass, and 101 fails.
- **T3.7** Empty, non-digit and out-of-range IDs are rejected.

Create
- **T3.8** A valid request returns 201, `Location` and the Note Shape with string IDs, normalized tags, version 1 and the frozen timestamps.
- **T3.9** Missing `tags` creates a note with `[]`.
- **T3.10** A wrong field type, `tags: null` or an unknown field returns 400.
- **T3.21** An unpaired surrogate in a note or tag returns 400 and stores nothing.

Request checks and errors
- **T3.12** A body of exactly 64 KB passes the size check, and one byte more returns 413.
- **T3.13** A wrong or missing content type returns 415.
- **T3.14** Malformed JSON returns 400 in the error envelope.
- **T3.15** Each domain error returns its status, code and error envelope.
- **T3.16** An unexpected exception returns 500 `INTERNAL_ERROR` without leaking its message.

Idempotency (concurrency test first)
- **T3.17** Concurrent creates with one key store one note.
- **T3.18** Repeating a key returns the original note and creates nothing.
- **T3.19** A request without the header returns 400 and creates nothing.
- **T3.20** A key that is not a UUID returns 400.

---

## Slice 4: `GET /notes/{id}` and `PATCH /notes/{id}`

**Scope:** Read one note, and replace its tags with optimistic locking. Reuses validation, errors and request checks from Slice 3.

**Files touched:** `app/domain/errors.py`, `app/api/errors.py`, `app/api/schemas.py`, `app/api/notes.py`, `app/services/note_service.py`, `app/repositories/interfaces.py`, `app/repositories/in_memory_note_repository.py`, `tests/integration/test_get_note.py`, `tests/integration/test_update_tags.py`, `tests/integration/test_errors.py`

**Changes, in build order:**

1. `GET`:
   - Return the note with its tags, read as one consistent snapshot.
   - Unknown ID returns 404; invalid ID returns 400.
2. `PATCH`:
   - `tags` and `version` are required.
   - Version check, tag replacement, `version` increment and `last_modified_at` update happen as one locked operation.
   - Unknown note returns 404; stale version returns 409 `VERSION_CONFLICT`.

**Verify:**
- Create a note, then `curl -i localhost:8000/notes/<note_id>`. Try `/notes/999999` and `/notes/abc`.
- `curl -i -X PATCH localhost:8000/notes/<note_id> -H 'Content-Type: application/json' -d '{"tags":["second","test"],"version":1}'` returns 200 and version 2.
- Repeat it and get 409.

**Tests:**

Read
- **T4.1** Reading a created note returns the same body as the create response.
- **T4.2** Reading an unknown note ID returns 404.
- **T4.3** Reading an invalid note ID returns 400.

Update (concurrency test first)
- **T4.4** Of two concurrent updates with one version, one succeeds, one gets 409, and the winner's tags remain.
- **T4.5** An update replaces tags, increments `version` and changes `last_modified_at` but not `created_at`.
- **T4.6** `[]` clears all tags.
- **T4.7** Missing `tags` or `version`, or `tags: null`, returns 400.
- **T4.8** Updating an unknown note returns 404.

---

## Slice 5: `GET /search/`

**Scope:** Search by customer and tags, with pagination, including the search index that stands in for Elasticsearch.

**Files touched:** `app/domain/note_with_tags.py`, `app/domain/note_order.py`, `app/domain/validation.py`, `app/api/search.py`, `app/api/schemas.py`, `app/services/search_service.py`, `app/services/note_service.py`, `app/repositories/interfaces.py`, `app/repositories/in_memory_note_repository.py`, `app/repositories/in_memory_search_index.py`, `app/main.py`, `tests/unit/test_search_index.py`, `tests/unit/test_search_routing.py`, `tests/integration/test_search_customer.py`, `tests/integration/test_search_customer_tags.py`, `tests/integration/test_search_global.py`, `tests/search_helpers.py`

**Changes, in build order:**

1. Customer search, served from the note repository:
   - `limit` default 10, from 1 to 100. Invalid `limit` or `cursor` returns 400, including a `cursor` that matches no note.
   - Sort `created_at DESC, external_id DESC` (numeric); inclusive cursor. The sort key is defined once and reused by the search index.
   - Fetch `limit + 1` to set `has_more` and `next_cursor`.
2. Tag filter:
   - Repeated `tag` parameters, normalized like writes. Maximum 50 after deduplication; an empty tag returns 400.
   - A note must have all searched tags. Returned notes include all their tags.
3. Search index:
   - Interface to save a note, and to search by tags with cursor and limit, with an in-memory implementation.
   - The note service saves to the index after a successful create or tag update.
   - The index ignores a note older than the version it already holds.
4. Cross-customer search:
   - With `customer_id` → note repository. Without → search index.
   - Tags only returns matching notes across customers; no filters returns all notes.
   - Same validation, pagination and response shape.

**Verify:**
- Create 5 notes, call `curl 'localhost:8000/search/?customer_id=123&limit=2'` and follow `next_cursor`. Each note appears once, newest first.
- `curl 'localhost:8000/search/?customer_id=123&tag=Second&tag=test'` returns only notes with both tags.
- `curl 'localhost:8000/search/?tag=test'` and `curl 'localhost:8000/search/?limit=2'` return results across customers.

**Tests:**

Customer search
- **T5.1** Only the requested customer's notes are returned, newest first.
- **T5.2** Zero, fewer than limit, exactly limit and limit + 1 results give correct `data`, `has_more` and `next_cursor`.
- **T5.3** Notes with identical `created_at` and different ID lengths page in numeric ID order without gaps or repeats.
- **T5.4** A note created while paging does not appear in later pages.
- **T5.5** An invalid `limit` or `cursor` returns 400.
Tag filter (all-match test first)
- **T5.7** A note with only some of the searched tags is excluded.
- **T5.8** Case and whitespace variants of a search tag match.
- **T5.9** No matches returns 200 with empty `data`.
- **T5.10** More than 50 tags returns 400.
- **T5.11** A cursor note that no longer matches the tags still positions the page.
- **T5.12** Search reflects a tag update immediately.

Search index
- **T5.13** A create and a tag update both reach the index.
- **T5.14** Saving an older version does not replace a newer one.

Cross-customer search
- **T5.15** Each of the four filter combinations uses the correct source.
- **T5.16** Tag search across customers returns only notes matching all normalized tags.
- **T5.17** Search without filters returns all notes across customers, newest first.
- **T5.18** Cross-customer pagination gives correct `has_more` and `next_cursor` with no gaps or repeats.

---

## Design test plan coverage

| Test plan item | Tests |
| --- | --- |
| All-match | T5.7, T5.16 |
| Normalization on write and search | T3.4, T5.8, T5.16 |
| Pagination boundaries | T5.2, T5.3, T5.18 |
| Concurrent update | T4.4 |
| Concurrent idempotent create | T3.17 |

## In-memory limits

- Data is lost on restart.
- Runs as a single process; separate processes would each hold their own data.
- The design's scale targets are not covered.
