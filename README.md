# Hybrid WORM Document Storage

A locally-run reference implementation of a **hybrid SEC Rule 17a-4(f)** compliance
architecture for financial documents shared between a household and their advisor:
**MinIO Object Lock (WORM)** + a **hash-chained, append-only Postgres audit trail**,
wired together so each layer catches what the other misses.

The backend (`app/`) is written to production-quality standards. The UI (`ui/`) is a
throwaway POC — plain HTML/JS, no build step.

---

## Compliance background (read this first)

SEC Rule 17a-4(f) governs how broker-dealers must preserve electronic records. The
2022 amendments (effective 2023-01-03, compliance deadline 2023-05-03; Release
No. 34-96034) created **two independent, alternative** compliance paths — a system
only needs to satisfy *one*:

| Path | What it requires | Where |
|---|---|---|
| **A — WORM** | Non-erasable, non-rewriteable storage format | `17 CFR 240.17a-4(f)(2)(ii)` |
| **B — Audit-Trail** | A complete, time-stamped record of every modification/deletion, sufficient to reconstruct the original record and every interim version | `17 CFR 240.17a-4(f)(2)(i)(A)` |

**Neither path is mandatory over the other, and combining them is not a regulatory
requirement.** This project builds both anyway, as deliberate defense-in-depth:

- **Object Lock proves the bytes** — once written, a document cannot be altered or
  deleted before its retention period expires, full stop, even by an administrator.
  It says nothing about *who* touched a record or *why*.
- **The audit trail proves the business context** — who created/viewed/replaced a
  record and when, and lets you reconstruct every prior version. But by itself, it
  runs on ordinary mutable storage; if the audit-trail logic is ever compromised,
  nothing else backstops it.
- **Together**, each layer's blind spot is the other's core guarantee. A
  reconciliation endpoint (`/reconcile`, see below) makes that relationship provable,
  not just architecturally implied.

This "hybrid is best practice, not a rule requirement" framing, the two-path
mechanics above, and the WORM-vendor landscape were all verified against primary
sources (SEC Federal Register text, FINRA's rule chart, AWS/Cohasset's assessment
scope) in an earlier research pass — see the project history if you want the full
citation trail.

### Compliance requirement → implementation

| Requirement | Implementation | Code |
|---|---|---|
| Non-erasable, non-rewriteable storage | MinIO bucket created with Object Lock enabled; every object written under **COMPLIANCE mode** retention (not even root can delete/shorten it) | `app/storage/worm.py` |
| Complete, time-stamped audit trail of all modifications/deletions | Hash-chained `audit_events` table — every row covers its own fields + the previous row's hash | `app/db/audit_repo.py` |
| Audit trail must be tamper-evident, not just present | (1) DB triggers reject UPDATE/DELETE/TRUNCATE outright; (2) even if that trigger were bypassed, the hash chain independently proves it — `GET /audit/verify` re-walks the whole chain and reports the exact broken row | `migrations/versions/0002_*.py`, `app/db/audit_repo.py::verify_chain` |
| Identity of who created/modified/deleted a record | Every audit event records a required `actor` (`X-Actor-Id` header) | `app/security/actor.py` |
| Ability to reconstruct the original record and every interim version | Version-aware document model — every upload creates a new immutable version row + new WORM object; prior versions are never overwritten | `app/services/documents.py`, `document_versions` table |
| Download/produce records and their audit trail on request | `GET /documents/{id}/versions/{n}/content` (record), `GET /audit/events` (audit trail), both machine- and human-readable JSON/binary | `app/api/documents.py`, `app/api/audit.py` |
| Third-party/designated-officer access to records | *Not implemented* — this is an organizational/legal undertaking (a D3P agreement or Designated Executive Officer Undertaking), not a software feature. Noted here so it isn't mistaken for an oversight. | — |

---

## The hybrid seam, concretely

This is what makes it a *hybrid* system rather than two subsystems that happen to
share a database:

1. **Atomic co-write.** Uploading a version writes the WORM object to MinIO *first*
   (capturing its `etag`/`sha256`/`retain_until`), then writes the version row *and*
   its chained audit event in one Postgres transaction. A failed DB write can never
   leave an audit trail pointing at an object that isn't durably locked.
2. **`POST /documents/{id}/versions/{n}/reconcile`.** Re-reads the live MinIO object
   (`head_object`, optionally a deep re-hash) and compares it against what the audit
   trail recorded at write time. If someone tampers with the Postgres metadata, this
   catches an etag/sha256 mismatch. If someone tampers with the object, Object Lock
   should have refused the write outright — and if that were somehow bypassed, this
   would still show a hash mismatch.
3. **Two independent break-detectors.** `GET /audit/verify` (cryptographic) and
   `/reconcile` (cross-layer) can fail independently, for different reasons — see
   [Functional testing](#functional-testing) for a scripted demonstration of both.

---

## Quickstart

Requires [`uv`](https://docs.astral.sh/uv/), Docker, and Docker Compose.

```bash
cp .env.example .env          # local-dev defaults; override RETENTION_DAYS etc. here
make up                       # start MinIO + Postgres
make migrate                  # create tables + append-only triggers
make run                      # uv run uvicorn app.main:app --reload --port 8000
```

Open `ui/index.html` directly in a browser (no server needed — CORS is permissive by
default) to upload/browse/reconcile documents through the POC UI, or drive the API
directly (`curl`, the OpenAPI docs at `http://localhost:8000/docs`, or the scripted
flow below).

```bash
make e2e                      # scripted walkthrough: upload -> version -> download
                               # -> audit -> verify -> reconcile -> WORM-delete denial
make tamper                   # bypass the append-only trigger and mutate one row
curl -s localhost:8000/audit/verify | python3 -m json.tool   # now reports valid=false
```

---

## API surface

All mutating and read endpoints require an `X-Actor-Id` header (see
[POC limitations](#poc-limitations)).

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/households/{household_id}/documents` | Upload a file → new logical document + v1 |
| `POST` | `/documents/{document_id}/versions` | Upload a new, immutable version |
| `GET` | `/households/{household_id}/documents` | List a household's documents |
| `GET` | `/documents/{document_id}` | Document metadata + full version history |
| `GET` | `/documents/{document_id}/versions` | Version list only |
| `GET` | `/documents/{document_id}/versions/{version_no}/content` | Download a specific version |
| `GET` | `/audit/events` | List audit events (`household_id`, `document_id`, `event_type`, `after_seq` filters) |
| `GET` | `/audit/verify` | Re-walk the hash chain; reports the first broken row, if any |
| `POST` | `/documents/{document_id}/versions/{version_no}/reconcile` | Hybrid cross-check: WORM object vs. audit-recorded metadata |
| `GET` | `/healthz` | DB + MinIO reachability, Object Lock status |

Full request/response schemas: `http://localhost:8000/docs` (FastAPI's generated
OpenAPI UI) once the app is running.

`household_id` is the key identifier every document is scoped and stored under (it
appears as the first segment of every WORM object key:
`{household_id}/{document_id}/v{n}/{sha256}-{filename}`).

---

## Functional testing

### Sample documents (`samples/`)

Small, clearly-labeled **synthetic** PDFs (not real financial data), generated by
`scripts/generate_samples.py`:

- `acct_statement_2026Q1.pdf` / `acct_statement_2026Q1_corrected.pdf` — a brokerage
  statement and its corrected re-issue, meant to be uploaded as v1/v2 of the same
  logical document.
- `w9_johndoe.pdf` — a synthetic W-9.
- `risk_questionnaire.pdf` — a synthetic risk-tolerance questionnaire, tagged to a
  second household (`HH-1002`) for exercising household-scoping.

### Scripted end-to-end flow

`make e2e` (`scripts/e2e_flow.py`) drives the full hybrid story against a running
API:

1. Upload `acct_statement_2026Q1.pdf` as v1 of a new document under `HH-1001`.
2. Upload the corrected statement as v2 of the *same* document.
3. List household documents (current version = 2, 2 versions total).
4. Fetch full version history.
5. Download v1 and confirm its bytes hash to the sha256 recorded at upload time.
6. List the household's audit events (`DOCUMENT_CREATED`, two `VERSION_UPLOADED`,
   `DOCUMENT_DOWNLOADED`).
7. `GET /audit/verify` → `valid: true`.
8. `POST /reconcile?deep=true` on v2 → all checks pass.
9. Attempt to permanently delete v1's specific object version directly against
   MinIO → denied (`InvalidRequest`/`AccessDenied`, WORM-protected).

### Tamper detection (`make tamper`)

`scripts/tamper.sql` simulates a privileged actor (e.g. a database superuser)
bypassing the append-only trigger: it disables `audit_no_update`, mutates one audit
row's payload, then re-enables the trigger. Run it after `make e2e`, then re-check:

```bash
curl -s localhost:8000/audit/verify | python3 -m json.tool
# {"valid": false, "events_checked": 1, "first_bad_seq": 2,
#  "reason": "row_hash does not match recomputed hash (row content was altered)"}
```

This is the point of the hash chain: the trigger alone is a speed bump for a
privileged actor, but the chain is cryptographic evidence that survives the bypass.

### Automated tests

```bash
make test-unit          # no docker required -- hash-chain math, key scheme
make up && make migrate
make test-integration   # requires docker -- triggers, WORM immutability,
                         # tamper detection, versioning, household scoping, reconcile
make test               # both
```

`test-integration` truncates and reseeds the local dev database's `audit_events` /
`documents` / `document_versions` / `households` tables before every test (see
`tests/integration/conftest.py`) so tests are order-independent — don't run it
against a database you want to keep demo data in.

---

## POC limitations

Documented deliberately, with the production upgrade path for each:

| Limitation | Why (for this POC) | Production upgrade path |
|---|---|---|
| **Actor identity is unauthenticated.** `X-Actor-Id` is a required but client-supplied, unvalidated header. | Avoids building full auth for a storage-architecture demo. | Derive the actor from a verified OIDC/JWT identity; never trust a client-supplied header. |
| **The local Postgres user is a superuser.** Standard docker `postgres` image behavior for `POSTGRES_USER`. This is *why* `make tamper` works — a real deployment shouldn't let the app's own DB role bypass the append-only trigger. | Simplifies local setup. | Run the application under a role with no DDL/TRUNCATE/trigger-alteration privileges, separate from any admin/migration role. |
| **Short default retention (`RETENTION_DAYS=1`).** | A 6-year WORM lock would permanently consume local disk for every test run. | Set `RETENTION_DAYS=2190` (~6 years, the 17a-4 record-retention period) in production. |
| **In-memory hashing/upload.** Files are read fully into memory to compute sha256 before writing. | Simplicity; sample documents are small. | Stream + chunk-hash large uploads; enforce `APP_MAX_UPLOAD_BYTES` earlier in the request lifecycle. |
| **No Designated Third Party / Designated Executive Officer Undertaking.** | This is a legal/organizational filing, not a software feature. | Out of scope for this codebase — handled by compliance/legal, referencing this system's `/audit/events` and `/documents/*/content` endpoints as the "download and produce" mechanism. |
| **Orphaned WORM objects are possible.** If the DB transaction fails *after* the MinIO write succeeds, the object is immutably locked but has no version row pointing at it. | Acceptable for a POC; the object is harmless (never claimed as a valid record) and self-expires at `retain_until`. | Add a periodic reconciliation sweep that lists bucket objects with no matching `document_versions.object_key` and reports/quarantines them. |

---

## Project structure

```
app/
├── main.py              # FastAPI app factory + startup bucket bootstrap
├── config.py             # env-driven settings (pydantic-settings)
├── db/
│   ├── models.py          # SQLAlchemy ORM: households, documents, document_versions, audit_events
│   ├── engine.py           # sync SQLAlchemy engine/session
│   └── audit_repo.py        # hash-chain writer (append_event) + verifier (verify_chain)
├── storage/
│   ├── worm.py             # Object Lock bucket bootstrap + COMPLIANCE-mode put/head/get
│   ├── keys.py              # household-scoped, version-addressed object key scheme
│   └── client.py             # boto3 S3 client factory (MinIO today, same code for AWS S3)
├── services/
│   ├── documents.py         # upload/version orchestration -- the atomic co-write
│   ├── audit.py               # audit event queries + verify
│   └── reconcile.py            # the hybrid WORM<->audit cross-check
├── api/                    # FastAPI routers (documents, audit, health)
└── security/actor.py       # required X-Actor-Id dependency

migrations/versions/
├── 0001_core_tables.py      # households, documents, document_versions, audit_events
└── 0002_audit_append_only_triggers.py  # BEFORE UPDATE/DELETE/TRUNCATE -> RAISE EXCEPTION

ui/            # throwaway HTML/JS POC
samples/       # synthetic sample documents
scripts/       # e2e_flow.py, tamper.sql, generate_samples.py
tests/
├── unit/         # no docker required
└── integration/  # require `make up && make migrate`
```

## Stack notes

Sync (not async) throughout, deliberately: the hash chain requires a serialized
critical section (read chain head → compute hash → insert), which is far easier to
reason about synchronously than under async interleaving, and `boto3` is sync-only
anyway. FastAPI runs sync `def` routes in its own threadpool, so this costs nothing
in ergonomics. Storage access goes through `boto3` rather than the `minio` SDK
specifically because it exposes Object Lock as native `put_object`/`head_object`
parameters — the same client code runs unchanged against real AWS S3 in production;
only `MINIO_ENDPOINT_URL` changes.
