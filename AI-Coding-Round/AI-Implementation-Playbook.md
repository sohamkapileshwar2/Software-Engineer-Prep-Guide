# AI-Assisted Implementation Playbook: Notes & Tagging Service

How to go from a short `design.md` to a working, tested service with AI in an interview, step by step instead of one-shotting it.

## Core Idea

The interviewer isn't grading whether AI can write the code. They're grading how you drive the AI:

- Specific, scoped prompts.
- Small, verifiable slices.
- Reviewing every output before accepting it.
- Rejecting additions that are out of scope.
- A working, tested result at the end.

Per the interview playbook, Execution is ~40% and AI Tool Utilization is ~15–20%. Explicit red flags:

- Blind acceptance of AI output.
- Accepting AI-suggested features outside the requirements.
- No tests or validation.
- Not reviewing code before integrating it.

## The Loop (repeat for every slice)

```
State intent aloud
   → Prompt ONE slice (scoped + constrained)
   → Read the diff aloud
   → Run / test
   → Fix or push back
   → Move on
```

Anatomy of a good prompt:

| Part | Example |
| --- | --- |
| Context | "Follow design.md." |
| Scope | "Implement slice 3 from plan.md only." |
| Constraints | "Don't add auth, DB, Docker, or features I didn't ask for." |
| Done check | "Write the concurrency test first and show it failing." |

---

## Step 0: Before the Interview (setup, not code)

- Python venv with `fastapi uvicorn pytest httpx` already installed.
- AI tool (Claude Code / Cursor) logged in and tested.
- curl / Postman working.

Setup delays get logged against you, so do this beforehand.

Keep a conventions prompt ready to paste at the start (or put it in `CLAUDE.md` / a rules file, which many tools read automatically):

```
Conventions for this project:
- Python 3.11, FastAPI, Pydantic v2, pytest. In-memory storage only.
- Layers: api → service → repo. Business rules live in service, never in routes.
- Do NOT add: auth, databases, Docker, logging frameworks, or any feature I didn't ask for.
- Keep changes minimal and only touch the files I name.
- After writing code, tell me how to verify it.
```

---

## Step 1: Write a Minimal design.md (~10–15 min of the design half)

Write it yourself, at about one screen in length. Sections:

- **Assumptions / out of scope:** auth out, in-memory storage, `customerId` is opaque.
- **API contract:** 3–5 endpoints, request/response, status codes.
- **Validation rules:** content non-empty and ≤ 500 chars, tags are strings, normalization.
- **Entities:** Note (`id`, `customerId`, `content`, `tags`, `createdAt`, `updatedAt`).
- **In-memory structures + their limits:** dict by id, customer → ids, tag → ids (inverted index), lock.
- **HLD:** 4–5 boxes, plus one sentence on scale (Postgres + `note_tags` join table + indexes; Elasticsearch only if global or keyword search needs it).
- **Build order + stretch goals.**

**Prompt 1: use AI as a reviewer, not an author**

```
Review design.md as a senior engineer. Find gaps or ambiguities in: the API contract,
validation, status codes, and AND-semantics for tag search. List issues only — don't
rewrite the doc and don't suggest new features beyond the stated scope.

Give me the suggestions as a list which i can keep/drop and add optional notes on how
to incorporate those.
```

Say out loud which suggestions you accept and which you reject, with reasons.

> "It suggests Redis caching. Rejecting that; there's no measured need at this scale."

---

## Step 2: Turn the Design into an Implementation Plan (no code)

The plan is the contract for everything after it: slices, files, verification and tests.

**Prompt 2: draft the plan**

```
Based on design.md, write an implementation plan in plan.md. No code yet.

Slices:
- At most 5 vertical slices, in chronological order, each implementable and testable on its own:
  1. Project skeleton, running app, health check, smoke test
  2. Entities and in-memory structures behind a repository interface
  3 onwards. APIs one by one, end to end, with validation and serializers
- Add shared code (validation, error handling, request checks) in the first slice that needs it.

For each slice give: scope, files touched, changes in build order, how I verify it
(commands and curl), and tests.

Tests:
- One line per test with an ID, so I can keep or drop each one.
- Only relevant tests. No padding.
- Mark core and concurrency tests to be written first.

Constraints:
- No database and no Elasticsearch: interfaces with in-memory implementations only.
- Don't add design decisions I haven't made. If something in design.md breaks or is
  ambiguous, list it to me in chat instead of deciding.
```

**Prompt 3: refine the plan** (one decision per prompt, or a short list)

```
Changes to the plan:
- <X> is out of scope. Remove it.
- Use <choice> instead of <proposal>. Do you see any issues with this choice?
- Record every difference from design.md in a "Changes from the design" section.
```

Decisions made at this stage in this build:

| Question or instruction | Result |
| --- | --- |
| "Why can't we just use `datetime.now()`?" | Dropped the injected clock. UTC `datetime.now`, tests freeze time with a library |
| "Use Snowflake IDs. Do you see any issues?" | IDs stored and returned as strings; check the library before adding it |
| "Don't add seeded customers" | Removed from plan |
| "Unicode NFC normalization is out of scope" | Removed from plan |
| "Define each test in one line" | Tests could be kept or dropped one by one |

**Check before approving:**

- Can each slice be run and tested without the next one?
- Does every design requirement map to a test?
- Is anything in the plan not asked for?
- Are open questions listed, not silently decided?

---

## Step 3: Implement Slice by Slice

Never start a slice until the previous one is verified.

**Prompt 4: implement one slice**

```
Implement slice <N> from plan.md only. Don't start the next one.
- Touch only the files this slice needs. If you need another, tell me why.
- For core and concurrency behaviour, write the test first and show it failing.
- Run the full test suite.
- Tell me exactly how to verify it, and list anything you decided that plan.md doesn't cover.
```

**What to verify in each slice:**

| Slice | Tests must prove | Manual check |
| --- | --- | --- |
| 1. Skeleton | App starts, health check returns 200 | `curl /health`, server hot reload works |
| 2. Entities and storage | Unique IDs under concurrency; a tag is stored once; no duplicate tag on a note | `pytest tests/unit -v` |
| 3. `POST /notes` | Validation limits; error shape; concurrent creates with one idempotency key store one note | Create, repeat with same key, send bad content type, oversized body, bad JSON |
| 4. `GET` and `PATCH` | Two concurrent updates give one 200 and one 409 | PATCH twice with the same version |
| 5. Search | All-match (AND); pagination boundaries; stable order; index ignores older versions | Follow `next_cursor` to the last page |

**Review the code before moving on.** Ask about anything you can't explain.

```
Why do we need <file / class / check>?
Make this implementation more explicit: <paste code>
```

**Prompt 5: prove an important test can fail**

```
Show that the concurrency test fails when the lock is removed. Don't leave the code changed.
```

**Debug with a hypothesis, not "fix it":**

```
This test fails: <paste output>. I think <hypothesis>. Reproduce it, confirm or reject
that, and propose the minimal fix. Don't change code until I agree.
```

**Close the slice:**

```
Commit this slice and push it.
```

Checklist before committing:

- Full test suite green.
- Manual check done.
- Diff read; nothing unrequested.
- `plan.md` still matches the code.

**Review catches from this build:**

| Prompt or finding | Change |
| --- | --- |
| ID library had no lock and could return `None` | Wrapper that locks and waits |
| "One domain file per entity" | Entities split into separate files |
| "Make get-or-create explicit" | Rewritten as check, then create |
| "Why store customers? Another service owns them" | Customer storage removed |
| "Why do we need this idempotency check?" | Confirmed: a replayed key must not add tags to the existing note |
| "Idempotency key must always be present" | Header made required, test updated |
| Unpaired surrogate in a note returned 500 and the note was still stored | Validation rule and test added |

When slices are small and the earlier ones are solid, two can be combined (here: slices 4 and 5). Verify each part separately.

---

## Step 4: Run API Tests End to End

Unit and integration tests use a test client. This step calls a real running server and leaves evidence you can review.

**Prompt 6: raw curl report**

```
Implementation is complete. Start a fresh server, run these API tests with curl, and
write the results to API_TEST_RESULTS.md. For every call include the curl command, the
raw request and the raw response.

1. Create a note for customer 1, author 1, with some dummy tags
2. Retrieve that note by customer ID only
3. Retrieve that note by tag search
4. Search for an unused tag: an empty list is returned
5. Add 10 notes in total across customers 1, 2 and 3, 10 tags each, with many shared tags
6. Run 5 searches with different tags, page size 1, and fetch every page

Add a summary table, a note-by-tag grid, and for each search the expected and returned
notes. Work out "expected" from the data you created, not from the search response.
```

Be exact about counts: "10 notes in total" and "10 notes per customer" are different tests.

**Optional follow-up: error cases**

```
Append raw curl calls for each error status: 400, 404, 409, 413 and 415.
```

**Review the report yourself:**

- Expected and returned notes match, in the right order.
- Multi-tag search returns only notes with all tags (check one search against the grid).
- Pagination has no gaps or repeats; the last page has `has_more: false` and a null cursor.
- Search tags with extra spaces or capitals still match.
- Status codes, headers and response shape match `design.md`.

A PASS written by the AI's own script is not proof. Spot-check at least one search by hand.

---

## Step 5: AI Review Pass (~2 min)

**Prompt 7**

```
Review the full codebase against design.md's acceptance criteria. List any criterion
not met, any bug, and any code I didn't ask for. Don't change anything yet.
```

You choose which fixes to apply. Owning code quality is part of the score.

Also probe wrong input by hand. In this build, an unknown query parameter (`?tags=x` instead of `?tag=x`) silently returned unfiltered results.

---

## Step 6: Stretch Goals, One at a Time (only if the core is green)

Priority order (pagination and idempotency are already core slices here):

1. Soft delete
2. Keyword search `q`

Each one is a single scoped prompt, a test, and a run. Example:

```
Add soft delete: DELETE /notes/{id} → 204, sets deletedAt. Deleted notes return 404
on get/patch and are excluded from search. Add 3 tests. Touch only repo, service, routes.
```

---

## Step 7: Wrap-Up (last ~5 min)

**Prompt 8**

```
Write README.md: how to run, curl examples, and a "Limitations" section for in-memory
storage (no durability, single process, RAM-bound, global lock), plus how I'd move to
Postgres (notes + tags + note_tags join table with indexes) behind the same repo interface.
```

**Talk track for the review phase:**

| Topic | What to say |
| --- | --- |
| Built vs skipped | List what's done; for each skipped item, give the reason (time, priority). |
| AI corrections | 1–2 concrete examples: "the ID library had no lock", "a bad character caused a 500 after the note was stored". |
| Scaling | Postgres + `note_tags` join table with indexes → read replicas → Elasticsearch via outbox/CDC when global or keyword search needs it → shard by `customer_id`. |
| Before production | Persistence, auth, observability, rate limiting. |
| How AI was used | As a partner: reviewer for the design, planner, generator for code and tests one slice at a time, debugging with my hypothesis. Never as an unread copy-paste source. |

---

## Time Budget: 30-Minute Implementation Window

Estimates, not measured from this build. Rehearse and adjust.

| Minute | Step | Checkpoint |
| --- | --- | --- |
| 0–4 | Step 2: plan | Plan agreed |
| 4–6 | Slice 1 | Server runs, smoke test green |
| 6–10 | Slice 2 | Unit tests green |
| 10–17 | Slice 3 | Create works end to end |
| 17–20 | Slice 4 | Concurrent update test green |
| 20–25 | Slice 5 | Search and pagination green |
| 25–28 | Step 4: API tests | Report reviewed |
| 28–30 | Steps 5 and 7 | Ready to walk through |

- Put all constraints in the first plan prompt. Each round of plan changes costs time.
- Behind schedule: drop optional tests and stretch goals, not verification.
- For a 45-minute window, add soft delete and keyword search after the API tests.

---

## Do / Don't

**Do**

- Narrate before every prompt: "Next I'm doing X because Y."
- Plan first, then implement one slice at a time.
- Name the slice, files and behaviour in prompts.
- Tell the AI what not to add.
- Read diffs aloud before accepting them.
- Ask "why" about code you can't explain.
- Check a library's behaviour before adding it.
- Run after every slice.
- Debug with a hypothesis.
- Leave a deliberate seam (the repository interface). When asked "how would you move to Postgres?", point at it: add a `PostgresNoteRepository`, and keep the services working against the interface.

**Don't**

- Prompt "build the notes API" in one shot.
- Accept hundreds of lines unread.
- Let the AI add Docker, a database, auth, or other unrequested features.
- Leave all testing for the end.
- Silently re-prompt until something works without explaining what went wrong.

---

## Quick Prompt Cheat Sheet

| Purpose | Prompt skeleton |
| --- | --- |
| Design review | "Review design.md … list issues only, no new features." |
| Planning | "Write plan.md: max 5 vertical slices with scope, files, changes, verification, one-line tests. No code." |
| Refine plan | "Remove X, use Y. Any issues with that choice? List breaking issues, don't decide." |
| Build a slice | "Implement slice N only. Test first for core behaviour. Run tests. Tell me how to verify." |
| Question code | "Why do we need <this>?" |
| Prove a test | "Show it fails without <the protection>." |
| Debug | "This fails: <output>. I think <hypothesis>. Confirm and propose the minimal fix." |
| API tests | "Run these cases with curl; write command, raw request and raw response to an MD file." |
| Review | "Review against design.md's acceptance criteria. List gaps, bugs, unrequested code. Don't change anything." |
| Docs | "Write README: run steps, curl examples, limitations, path to Postgres." |
