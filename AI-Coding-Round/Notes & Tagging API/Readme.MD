Prompt: Build an API for Customer Success Managers to create notes about a customer with optional tags. They search notes by customer and/or tags, where multiple tags means all must match, and can update a note's tags.

Expected: POST /notes, GET /notes?customerId=&tags=, PATCH /notes/{id}/tags. The server sets IDs and timestamps. Validation: content not empty and at most 500 characters. Correct status codes. Example curl calls. In-memory storage is fine if you name its limits.

Probes: pagination, soft delete, keyword search, how you'd model tags at scale (a join table and an index).