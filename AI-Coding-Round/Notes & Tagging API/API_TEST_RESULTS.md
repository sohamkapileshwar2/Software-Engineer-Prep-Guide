# API Test Results

- Run: 2026-11-28 17:57 UTC, commit `7249677`
- Server: fresh `uvicorn app.main:create_app --factory --port 8765` (empty in-memory data)
- IDs and keys belong to this run. A new run produces different ones.
- Notes are labelled N0 to N10 in creation order. Search results are newest first.
- **PASS** means the status, returned note IDs, order and paging fields matched what was expected from the created data.

## Summary

| Test | What | curl calls | Result |
| --- | --- | --- | --- |
| 1 | Create a note | 1 | PASS |
| 2 | Search by customer ID only | 1 | PASS |
| 3 | Search by tag | 1 | PASS |
| 4 | Search for an unused tag returns an empty list | 1 | PASS |
| 5 | Add 10 notes with 10 tags each | 10 | PASS |
| 6 | Five paginated tag searches | 15 | PASS |

## Test 1: Create a note for customer 1, author 1, with dummy tags

- Expected: 201, tags `welcome`, `dummy`, `sample`
- Result: **PASS** (this note is **N0**)

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 442d4db9-5a53-4697-b967-bb32f0096231' \
  -d '{"customer_id": "1", "author_id": 1, "note": "Note N0 for customer 1", "tags": ["welcome", "dummy", "sample"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 442d4db9-5a53-4697-b967-bb32f0096231
Content-Length: 110

{"customer_id": "1", "author_id": 1, "note": "Note N0 for customer 1", "tags": ["welcome", "dummy", "sample"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 236
content-type: application/json
location: /notes/120221415042449408

{"note_id":"120221415042449408","customer_id":"1","author_id":1,"note":"Note N0 for customer 1","tags":["welcome","dummy","sample"],"version":1,"created_at":"2026-11-28T17:56:58.952834Z","last_modified_at":"2026-11-28T17:56:58.952834Z"}
```

## Test 2: Search by customer ID only

- Expected notes: N0
- Returned notes: N0
- Result: **PASS**

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?customer_id=1'
```

**Raw request**

```http
GET /search/?customer_id=1 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 283
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[{"note_id":"120221415042449408","customer_id":"1","author_id":1,"note":"Note N0 for customer 1","tags":["welcome","dummy","sample"],"version":1,"created_at":"2026-11-28T17:56:58.952834Z","last_modified_at":"2026-11-28T17:56:58.952834Z"}]}
```

## Test 3: Search by tag

- Expected notes: N0
- Returned notes: N0
- Result: **PASS**

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=dummy'
```

**Raw request**

```http
GET /search/?tag=dummy HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 283
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[{"note_id":"120221415042449408","customer_id":"1","author_id":1,"note":"Note N0 for customer 1","tags":["welcome","dummy","sample"],"version":1,"created_at":"2026-11-28T17:56:58.952834Z","last_modified_at":"2026-11-28T17:56:58.952834Z"}]}
```

## Test 4: Search for an unused tag returns an empty list

- Expected notes: (none)
- Returned notes: (none)
- Result: **PASS**

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=nonexistent'
```

**Raw request**

```http
GET /search/?tag=nonexistent HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 47
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[]}
```

## Test 5: Add 10 notes across customers 1, 2 and 3, with 10 tags each

- Result: **PASS**

### All notes

| Note | note_id | Customer | Tags |
| --- | --- | --- | --- |
| N0 | 120221415042449408 | 1 | welcome, dummy, sample |
| N1 | 120221415591903232 | 1 | vip, billing, urgent, support, renewal, pricing, follow up, bug, onboarding, demo |
| N2 | 120221415726120960 | 2 | support, renewal, pricing, follow up, bug, onboarding, demo, upsell, feedback, security |
| N3 | 120221415864532992 | 3 | follow up, bug, onboarding, demo, upsell, feedback, security, contract, churn risk, integration |
| N4 | 120221415994556416 | 1 | demo, upsell, feedback, security, contract, churn risk, integration, escalation, trial, invoice |
| N5 | 120221416132968448 | 2 | security, contract, churn risk, integration, escalation, trial, invoice, roadmap, vip, billing |
| N6 | 120221416271380480 | 3 | integration, escalation, trial, invoice, roadmap, vip, billing, urgent, support, renewal |
| N7 | 120221416405598208 | 1 | invoice, roadmap, vip, billing, urgent, support, renewal, pricing, follow up, bug |
| N8 | 120221416539815936 | 2 | billing, urgent, support, renewal, pricing, follow up, bug, onboarding, demo, upsell |
| N9 | 120221416674033664 | 3 | renewal, pricing, follow up, bug, onboarding, demo, upsell, feedback, security, contract |
| N10 | 120221416808251392 | 1 | bug, onboarding, demo, upsell, feedback, security, contract, churn risk, integration, escalation |

### Which note has which tag

| Tag | N0 | N1 | N2 | N3 | N4 | N5 | N6 | N7 | N8 | N9 | N10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| *customer* | 1 | 1 | 2 | 3 | 1 | 2 | 3 | 1 | 2 | 3 | 1 |
| welcome | x |  |  |  |  |  |  |  |  |  |  |
| dummy | x |  |  |  |  |  |  |  |  |  |  |
| sample | x |  |  |  |  |  |  |  |  |  |  |
| vip |  | x |  |  |  | x | x | x |  |  |  |
| billing |  | x |  |  |  | x | x | x | x |  |  |
| urgent |  | x |  |  |  |  | x | x | x |  |  |
| support |  | x | x |  |  |  | x | x | x |  |  |
| renewal |  | x | x |  |  |  | x | x | x | x |  |
| pricing |  | x | x |  |  |  |  | x | x | x |  |
| follow up |  | x | x | x |  |  |  | x | x | x |  |
| bug |  | x | x | x |  |  |  | x | x | x | x |
| onboarding |  | x | x | x |  |  |  |  | x | x | x |
| demo |  | x | x | x | x |  |  |  | x | x | x |
| upsell |  |  | x | x | x |  |  |  | x | x | x |
| feedback |  |  | x | x | x |  |  |  |  | x | x |
| security |  |  | x | x | x | x |  |  |  | x | x |
| contract |  |  |  | x | x | x |  |  |  | x | x |
| churn risk |  |  |  | x | x | x |  |  |  |  | x |
| integration |  |  |  | x | x | x | x |  |  |  | x |
| escalation |  |  |  |  | x | x | x |  |  |  | x |
| trial |  |  |  |  | x | x | x |  |  |  |  |
| invoice |  |  |  |  | x | x | x | x |  |  |  |
| roadmap |  |  |  |  |  | x | x | x |  |  |  |

### N1: customer 1, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: af673bc8-b5d4-4afd-8da5-d23fe2d0b938' \
  -d '{"customer_id": "1", "author_id": 1, "note": "Note N1 for customer 1", "tags": ["vip", "billing", "urgent", "support", "renewal", "pricing", "follow up", "bug", "onboarding", "demo"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: af673bc8-b5d4-4afd-8da5-d23fe2d0b938
Content-Length: 183

{"customer_id": "1", "author_id": 1, "note": "Note N1 for customer 1", "tags": ["vip", "billing", "urgent", "support", "renewal", "pricing", "follow up", "bug", "onboarding", "demo"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 302
content-type: application/json
location: /notes/120221415591903232

{"note_id":"120221415591903232","customer_id":"1","author_id":1,"note":"Note N1 for customer 1","tags":["vip","billing","urgent","support","renewal","pricing","follow up","bug","onboarding","demo"],"version":1,"created_at":"2026-11-28T17:56:59.083803Z","last_modified_at":"2026-11-28T17:56:59.083803Z"}
```

### N2: customer 2, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 20fa32c2-bca6-477b-a800-1ce7e2b0b473' \
  -d '{"customer_id": "2", "author_id": 1, "note": "Note N2 for customer 2", "tags": ["support", "renewal", "pricing", "follow up", "bug", "onboarding", "demo", "upsell", "feedback", "security"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 20fa32c2-bca6-477b-a800-1ce7e2b0b473
Content-Length: 189

{"customer_id": "2", "author_id": 1, "note": "Note N2 for customer 2", "tags": ["support", "renewal", "pricing", "follow up", "bug", "onboarding", "demo", "upsell", "feedback", "security"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 308
content-type: application/json
location: /notes/120221415726120960

{"note_id":"120221415726120960","customer_id":"2","author_id":1,"note":"Note N2 for customer 2","tags":["support","renewal","pricing","follow up","bug","onboarding","demo","upsell","feedback","security"],"version":1,"created_at":"2026-11-28T17:56:59.115865Z","last_modified_at":"2026-11-28T17:56:59.115865Z"}
```

### N3: customer 3, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 1d1d4b84-67ea-4687-a570-97d1af56af84' \
  -d '{"customer_id": "3", "author_id": 1, "note": "Note N3 for customer 3", "tags": ["follow up", "bug", "onboarding", "demo", "upsell", "feedback", "security", "contract", "churn risk", "integration"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 1d1d4b84-67ea-4687-a570-97d1af56af84
Content-Length: 197

{"customer_id": "3", "author_id": 1, "note": "Note N3 for customer 3", "tags": ["follow up", "bug", "onboarding", "demo", "upsell", "feedback", "security", "contract", "churn risk", "integration"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 316
content-type: application/json
location: /notes/120221415864532992

{"note_id":"120221415864532992","customer_id":"3","author_id":1,"note":"Note N3 for customer 3","tags":["follow up","bug","onboarding","demo","upsell","feedback","security","contract","churn risk","integration"],"version":1,"created_at":"2026-11-28T17:56:59.148117Z","last_modified_at":"2026-11-28T17:56:59.148117Z"}
```

### N4: customer 1, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 1d3fb54b-048a-4b65-b2d9-e1a487e5b3bf' \
  -d '{"customer_id": "1", "author_id": 1, "note": "Note N4 for customer 1", "tags": ["demo", "upsell", "feedback", "security", "contract", "churn risk", "integration", "escalation", "trial", "invoice"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 1d3fb54b-048a-4b65-b2d9-e1a487e5b3bf
Content-Length: 197

{"customer_id": "1", "author_id": 1, "note": "Note N4 for customer 1", "tags": ["demo", "upsell", "feedback", "security", "contract", "churn risk", "integration", "escalation", "trial", "invoice"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 316
content-type: application/json
location: /notes/120221415994556416

{"note_id":"120221415994556416","customer_id":"1","author_id":1,"note":"Note N4 for customer 1","tags":["demo","upsell","feedback","security","contract","churn risk","integration","escalation","trial","invoice"],"version":1,"created_at":"2026-11-28T17:56:59.179856Z","last_modified_at":"2026-11-28T17:56:59.179856Z"}
```

### N5: customer 2, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 5da8a316-c394-49e2-bfaf-915acfd09c05' \
  -d '{"customer_id": "2", "author_id": 1, "note": "Note N5 for customer 2", "tags": ["security", "contract", "churn risk", "integration", "escalation", "trial", "invoice", "roadmap", "vip", "billing"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 5da8a316-c394-49e2-bfaf-915acfd09c05
Content-Length: 196

{"customer_id": "2", "author_id": 1, "note": "Note N5 for customer 2", "tags": ["security", "contract", "churn risk", "integration", "escalation", "trial", "invoice", "roadmap", "vip", "billing"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 315
content-type: application/json
location: /notes/120221416132968448

{"note_id":"120221416132968448","customer_id":"2","author_id":1,"note":"Note N5 for customer 2","tags":["security","contract","churn risk","integration","escalation","trial","invoice","roadmap","vip","billing"],"version":1,"created_at":"2026-11-28T17:56:59.212230Z","last_modified_at":"2026-11-28T17:56:59.212230Z"}
```

### N6: customer 3, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 5dc08b92-4fb5-4e79-88a8-9926ebb632fe' \
  -d '{"customer_id": "3", "author_id": 1, "note": "Note N6 for customer 3", "tags": ["integration", "escalation", "trial", "invoice", "roadmap", "vip", "billing", "urgent", "support", "renewal"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 5dc08b92-4fb5-4e79-88a8-9926ebb632fe
Content-Length: 190

{"customer_id": "3", "author_id": 1, "note": "Note N6 for customer 3", "tags": ["integration", "escalation", "trial", "invoice", "roadmap", "vip", "billing", "urgent", "support", "renewal"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 309
content-type: application/json
location: /notes/120221416271380480

{"note_id":"120221416271380480","customer_id":"3","author_id":1,"note":"Note N6 for customer 3","tags":["integration","escalation","trial","invoice","roadmap","vip","billing","urgent","support","renewal"],"version":1,"created_at":"2026-11-28T17:56:59.245143Z","last_modified_at":"2026-11-28T17:56:59.245143Z"}
```

### N7: customer 1, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: f7fbe540-11e9-4506-b47d-2bbd9e529773' \
  -d '{"customer_id": "1", "author_id": 1, "note": "Note N7 for customer 1", "tags": ["invoice", "roadmap", "vip", "billing", "urgent", "support", "renewal", "pricing", "follow up", "bug"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: f7fbe540-11e9-4506-b47d-2bbd9e529773
Content-Length: 183

{"customer_id": "1", "author_id": 1, "note": "Note N7 for customer 1", "tags": ["invoice", "roadmap", "vip", "billing", "urgent", "support", "renewal", "pricing", "follow up", "bug"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 302
content-type: application/json
location: /notes/120221416405598208

{"note_id":"120221416405598208","customer_id":"1","author_id":1,"note":"Note N7 for customer 1","tags":["invoice","roadmap","vip","billing","urgent","support","renewal","pricing","follow up","bug"],"version":1,"created_at":"2026-11-28T17:56:59.277068Z","last_modified_at":"2026-11-28T17:56:59.277068Z"}
```

### N8: customer 2, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 7730fe0d-2acd-4fdf-86c5-0204dcc4b1a4' \
  -d '{"customer_id": "2", "author_id": 1, "note": "Note N8 for customer 2", "tags": ["billing", "urgent", "support", "renewal", "pricing", "follow up", "bug", "onboarding", "demo", "upsell"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 7730fe0d-2acd-4fdf-86c5-0204dcc4b1a4
Content-Length: 186

{"customer_id": "2", "author_id": 1, "note": "Note N8 for customer 2", "tags": ["billing", "urgent", "support", "renewal", "pricing", "follow up", "bug", "onboarding", "demo", "upsell"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 305
content-type: application/json
location: /notes/120221416539815936

{"note_id":"120221416539815936","customer_id":"2","author_id":1,"note":"Note N8 for customer 2","tags":["billing","urgent","support","renewal","pricing","follow up","bug","onboarding","demo","upsell"],"version":1,"created_at":"2026-11-28T17:56:59.309474Z","last_modified_at":"2026-11-28T17:56:59.309474Z"}
```

### N9: customer 3, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 4a96b56b-7773-441d-9d74-cf508b742156' \
  -d '{"customer_id": "3", "author_id": 1, "note": "Note N9 for customer 3", "tags": ["renewal", "pricing", "follow up", "bug", "onboarding", "demo", "upsell", "feedback", "security", "contract"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 4a96b56b-7773-441d-9d74-cf508b742156
Content-Length: 190

{"customer_id": "3", "author_id": 1, "note": "Note N9 for customer 3", "tags": ["renewal", "pricing", "follow up", "bug", "onboarding", "demo", "upsell", "feedback", "security", "contract"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 309
content-type: application/json
location: /notes/120221416674033664

{"note_id":"120221416674033664","customer_id":"3","author_id":1,"note":"Note N9 for customer 3","tags":["renewal","pricing","follow up","bug","onboarding","demo","upsell","feedback","security","contract"],"version":1,"created_at":"2026-11-28T17:56:59.341260Z","last_modified_at":"2026-11-28T17:56:59.341260Z"}
```

### N10: customer 1, PASS

**Command**

```bash
curl -i \
  -X POST \
  http://localhost:8765/notes \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 1befc107-8107-4613-b0c8-3c5be67835dc' \
  -d '{"customer_id": "1", "author_id": 1, "note": "Note N10 for customer 1", "tags": ["bug", "onboarding", "demo", "upsell", "feedback", "security", "contract", "churn risk", "integration", "escalation"]}'
```

**Raw request**

```http
POST /notes HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
Content-Type: application/json
Idempotency-Key: 1befc107-8107-4613-b0c8-3c5be67835dc
Content-Length: 199

{"customer_id": "1", "author_id": 1, "note": "Note N10 for customer 1", "tags": ["bug", "onboarding", "demo", "upsell", "feedback", "security", "contract", "churn risk", "integration", "escalation"]}
```

**Raw response**

```http
HTTP/1.1 201 Created
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 318
content-type: application/json
location: /notes/120221416808251392

{"note_id":"120221416808251392","customer_id":"1","author_id":1,"note":"Note N10 for customer 1","tags":["bug","onboarding","demo","upsell","feedback","security","contract","churn risk","integration","escalation"],"version":1,"created_at":"2026-11-28T17:56:59.373070Z","last_modified_at":"2026-11-28T17:56:59.373070Z"}
```

## Test 6: Five tag searches with page size 1, all pages fetched

Search E sends tags with extra spaces and capitals to check normalization.

### Search A: `vip` in all customers

- Expected notes (newest first): N7, N6, N5, N1
- Returned notes, in page order: N7, N6, N5, N1
- Pages fetched: 4
- Result: **PASS**

#### Search A, page 1: N7 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=vip&limit=1'
```

**Raw request**

```http
GET /search/?tag=vip&limit=1 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 364
content-type: application/json

{"has_more":true,"next_cursor":"120221416271380480","data":[{"note_id":"120221416405598208","customer_id":"1","author_id":1,"note":"Note N7 for customer 1","tags":["invoice","roadmap","vip","billing","urgent","support","renewal","pricing","follow up","bug"],"version":1,"created_at":"2026-11-28T17:56:59.277068Z","last_modified_at":"2026-11-28T17:56:59.277068Z"}]}
```

#### Search A, page 2: N6 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=vip&limit=1&cursor=120221416271380480'
```

**Raw request**

```http
GET /search/?tag=vip&limit=1&cursor=120221416271380480 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 371
content-type: application/json

{"has_more":true,"next_cursor":"120221416132968448","data":[{"note_id":"120221416271380480","customer_id":"3","author_id":1,"note":"Note N6 for customer 3","tags":["integration","escalation","trial","invoice","roadmap","vip","billing","urgent","support","renewal"],"version":1,"created_at":"2026-11-28T17:56:59.245143Z","last_modified_at":"2026-11-28T17:56:59.245143Z"}]}
```

#### Search A, page 3: N5 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=vip&limit=1&cursor=120221416132968448'
```

**Raw request**

```http
GET /search/?tag=vip&limit=1&cursor=120221416132968448 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 377
content-type: application/json

{"has_more":true,"next_cursor":"120221415591903232","data":[{"note_id":"120221416132968448","customer_id":"2","author_id":1,"note":"Note N5 for customer 2","tags":["security","contract","churn risk","integration","escalation","trial","invoice","roadmap","vip","billing"],"version":1,"created_at":"2026-11-28T17:56:59.212230Z","last_modified_at":"2026-11-28T17:56:59.212230Z"}]}
```

#### Search A, page 4: N1 (has_more: false)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=vip&limit=1&cursor=120221415591903232'
```

**Raw request**

```http
GET /search/?tag=vip&limit=1&cursor=120221415591903232 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 349
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[{"note_id":"120221415591903232","customer_id":"1","author_id":1,"note":"Note N1 for customer 1","tags":["vip","billing","urgent","support","renewal","pricing","follow up","bug","onboarding","demo"],"version":1,"created_at":"2026-11-28T17:56:59.083803Z","last_modified_at":"2026-11-28T17:56:59.083803Z"}]}
```

### Search B: `bug` AND `upsell` in all customers

- Expected notes (newest first): N10, N9, N8, N3, N2
- Returned notes, in page order: N10, N9, N8, N3, N2
- Pages fetched: 5
- Result: **PASS**

#### Search B, page 1: N10 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=bug&tag=upsell&limit=1'
```

**Raw request**

```http
GET /search/?tag=bug&tag=upsell&limit=1 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 380
content-type: application/json

{"has_more":true,"next_cursor":"120221416674033664","data":[{"note_id":"120221416808251392","customer_id":"1","author_id":1,"note":"Note N10 for customer 1","tags":["bug","onboarding","demo","upsell","feedback","security","contract","churn risk","integration","escalation"],"version":1,"created_at":"2026-11-28T17:56:59.373070Z","last_modified_at":"2026-11-28T17:56:59.373070Z"}]}
```

#### Search B, page 2: N9 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=bug&tag=upsell&limit=1&cursor=120221416674033664'
```

**Raw request**

```http
GET /search/?tag=bug&tag=upsell&limit=1&cursor=120221416674033664 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 371
content-type: application/json

{"has_more":true,"next_cursor":"120221416539815936","data":[{"note_id":"120221416674033664","customer_id":"3","author_id":1,"note":"Note N9 for customer 3","tags":["renewal","pricing","follow up","bug","onboarding","demo","upsell","feedback","security","contract"],"version":1,"created_at":"2026-11-28T17:56:59.341260Z","last_modified_at":"2026-11-28T17:56:59.341260Z"}]}
```

#### Search B, page 3: N8 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=bug&tag=upsell&limit=1&cursor=120221416539815936'
```

**Raw request**

```http
GET /search/?tag=bug&tag=upsell&limit=1&cursor=120221416539815936 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 367
content-type: application/json

{"has_more":true,"next_cursor":"120221415864532992","data":[{"note_id":"120221416539815936","customer_id":"2","author_id":1,"note":"Note N8 for customer 2","tags":["billing","urgent","support","renewal","pricing","follow up","bug","onboarding","demo","upsell"],"version":1,"created_at":"2026-11-28T17:56:59.309474Z","last_modified_at":"2026-11-28T17:56:59.309474Z"}]}
```

#### Search B, page 4: N3 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=bug&tag=upsell&limit=1&cursor=120221415864532992'
```

**Raw request**

```http
GET /search/?tag=bug&tag=upsell&limit=1&cursor=120221415864532992 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 378
content-type: application/json

{"has_more":true,"next_cursor":"120221415726120960","data":[{"note_id":"120221415864532992","customer_id":"3","author_id":1,"note":"Note N3 for customer 3","tags":["follow up","bug","onboarding","demo","upsell","feedback","security","contract","churn risk","integration"],"version":1,"created_at":"2026-11-28T17:56:59.148117Z","last_modified_at":"2026-11-28T17:56:59.148117Z"}]}
```

#### Search B, page 5: N2 (has_more: false)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?tag=bug&tag=upsell&limit=1&cursor=120221415726120960'
```

**Raw request**

```http
GET /search/?tag=bug&tag=upsell&limit=1&cursor=120221415726120960 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 355
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[{"note_id":"120221415726120960","customer_id":"2","author_id":1,"note":"Note N2 for customer 2","tags":["support","renewal","pricing","follow up","bug","onboarding","demo","upsell","feedback","security"],"version":1,"created_at":"2026-11-28T17:56:59.115865Z","last_modified_at":"2026-11-28T17:56:59.115865Z"}]}
```

### Search C: `billing` in customer 1

- Expected notes (newest first): N7, N1
- Returned notes, in page order: N7, N1
- Pages fetched: 2
- Result: **PASS**

#### Search C, page 1: N7 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?customer_id=1&tag=billing&limit=1'
```

**Raw request**

```http
GET /search/?customer_id=1&tag=billing&limit=1 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 364
content-type: application/json

{"has_more":true,"next_cursor":"120221415591903232","data":[{"note_id":"120221416405598208","customer_id":"1","author_id":1,"note":"Note N7 for customer 1","tags":["invoice","roadmap","vip","billing","urgent","support","renewal","pricing","follow up","bug"],"version":1,"created_at":"2026-11-28T17:56:59.277068Z","last_modified_at":"2026-11-28T17:56:59.277068Z"}]}
```

#### Search C, page 2: N1 (has_more: false)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?customer_id=1&tag=billing&limit=1&cursor=120221415591903232'
```

**Raw request**

```http
GET /search/?customer_id=1&tag=billing&limit=1&cursor=120221415591903232 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 349
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[{"note_id":"120221415591903232","customer_id":"1","author_id":1,"note":"Note N1 for customer 1","tags":["vip","billing","urgent","support","renewal","pricing","follow up","bug","onboarding","demo"],"version":1,"created_at":"2026-11-28T17:56:59.083803Z","last_modified_at":"2026-11-28T17:56:59.083803Z"}]}
```

### Search D: `pricing` AND `demo` in customer 2

- Expected notes (newest first): N8, N2
- Returned notes, in page order: N8, N2
- Pages fetched: 2
- Result: **PASS**

#### Search D, page 1: N8 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?customer_id=2&tag=pricing&tag=demo&limit=1'
```

**Raw request**

```http
GET /search/?customer_id=2&tag=pricing&tag=demo&limit=1 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 367
content-type: application/json

{"has_more":true,"next_cursor":"120221415726120960","data":[{"note_id":"120221416539815936","customer_id":"2","author_id":1,"note":"Note N8 for customer 2","tags":["billing","urgent","support","renewal","pricing","follow up","bug","onboarding","demo","upsell"],"version":1,"created_at":"2026-11-28T17:56:59.309474Z","last_modified_at":"2026-11-28T17:56:59.309474Z"}]}
```

#### Search D, page 2: N2 (has_more: false)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?customer_id=2&tag=pricing&tag=demo&limit=1&cursor=120221415726120960'
```

**Raw request**

```http
GET /search/?customer_id=2&tag=pricing&tag=demo&limit=1&cursor=120221415726120960 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 355
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[{"note_id":"120221415726120960","customer_id":"2","author_id":1,"note":"Note N2 for customer 2","tags":["support","renewal","pricing","follow up","bug","onboarding","demo","upsell","feedback","security"],"version":1,"created_at":"2026-11-28T17:56:59.115865Z","last_modified_at":"2026-11-28T17:56:59.115865Z"}]}
```

### Search E: ` FOLLOW  UP ` AND `Security` in customer 3

- Expected notes (newest first): N9, N3
- Returned notes, in page order: N9, N3
- Pages fetched: 2
- Result: **PASS**

#### Search E, page 1: N9 (has_more: true)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?customer_id=3&tag=%20FOLLOW%20%20UP%20&tag=Security&limit=1'
```

**Raw request**

```http
GET /search/?customer_id=3&tag=%20FOLLOW%20%20UP%20&tag=Security&limit=1 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:58 GMT
server: uvicorn
content-length: 371
content-type: application/json

{"has_more":true,"next_cursor":"120221415864532992","data":[{"note_id":"120221416674033664","customer_id":"3","author_id":1,"note":"Note N9 for customer 3","tags":["renewal","pricing","follow up","bug","onboarding","demo","upsell","feedback","security","contract"],"version":1,"created_at":"2026-11-28T17:56:59.341260Z","last_modified_at":"2026-11-28T17:56:59.341260Z"}]}
```

#### Search E, page 2: N3 (has_more: false)

**Command**

```bash
curl -i \
  'http://localhost:8765/search/?customer_id=3&tag=%20FOLLOW%20%20UP%20&tag=Security&limit=1&cursor=120221415864532992'
```

**Raw request**

```http
GET /search/?customer_id=3&tag=%20FOLLOW%20%20UP%20&tag=Security&limit=1&cursor=120221415864532992 HTTP/1.1
Host: localhost:8765
User-Agent: curl/8.14.1
Accept: */*
```

**Raw response**

```http
HTTP/1.1 200 OK
date: Sat, 28 Nov 2026 17:56:59 GMT
server: uvicorn
content-length: 363
content-type: application/json

{"has_more":false,"next_cursor":null,"data":[{"note_id":"120221415864532992","customer_id":"3","author_id":1,"note":"Note N3 for customer 3","tags":["follow up","bug","onboarding","demo","upsell","feedback","security","contract","churn risk","integration"],"version":1,"created_at":"2026-11-28T17:56:59.148117Z","last_modified_at":"2026-11-28T17:56:59.148117Z"}]}
```
