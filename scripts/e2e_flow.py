"""Scripted end-to-end functional walkthrough.

Exercises the full hybrid flow against a running API (`make up && make
migrate && make run` first): upload v1 -> upload v2 -> list -> history ->
download v1 (sha256 check) -> audit events -> verify (valid) -> reconcile
(matches) -> attempt an early WORM delete (must be denied).

The tamper-detection half of the story (`make tamper` then re-checking
`/audit/verify`) is deliberately NOT run automatically here, since it
mutates the database directly -- run it manually afterwards, e.g.:

    uv run python scripts/e2e_flow.py
    make tamper
    curl -s localhost:8000/audit/verify | python -m json.tool
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

import httpx

BASE_URL = "http://localhost:8000"
ACTOR = "amy.client@household1001.example"
HOUSEHOLD_ID = "HH-1001"
SAMPLES = Path(__file__).resolve().parent.parent / "samples"

HEADERS = {"X-Actor-Id": ACTOR}

# Deliberately read connection details from the environment (matching
# .env.example) rather than importing app.config -- this script simulates
# an external client and shouldn't depend on the app package's layout.
MINIO_ENDPOINT_URL = os.environ.get("MINIO_ENDPOINT_URL", "http://localhost:9000")
MINIO_ACCESS_KEY = os.environ.get("MINIO_ACCESS_KEY", "worm_minio_admin")
MINIO_SECRET_KEY = os.environ.get("MINIO_SECRET_KEY", "worm_minio_password")
MINIO_BUCKET = os.environ.get("MINIO_BUCKET", "worm-documents")


def step(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> None:
    client = httpx.Client(base_url=BASE_URL, headers=HEADERS, timeout=30)

    step("Health check")
    health = client.get("/healthz").json()
    print(health)
    if health["status"] != "ok":
        print("API is not fully healthy -- run `make up && make migrate` first.", file=sys.stderr)
        sys.exit(1)

    step("Upload v1: acct_statement_2026Q1.pdf")
    with open(SAMPLES / "acct_statement_2026Q1.pdf", "rb") as f:
        resp = client.post(
            f"/households/{HOUSEHOLD_ID}/documents",
            data={"title": "2026 Q1 Account Statement", "doc_type": "statement"},
            files={"file": ("acct_statement_2026Q1.pdf", f, "application/pdf")},
        )
    resp.raise_for_status()
    document = resp.json()
    document_id = document["id"]
    print(f"document_id={document_id} current_version_no={document['current_version_no']}")

    step("Upload v2: corrected statement")
    with open(SAMPLES / "acct_statement_2026Q1_corrected.pdf", "rb") as f:
        resp = client.post(
            f"/documents/{document_id}/versions",
            files={"file": ("acct_statement_2026Q1_corrected.pdf", f, "application/pdf")},
        )
    resp.raise_for_status()
    v2 = resp.json()
    print(f"version_no={v2['version_no']} sha256={v2['sha256'][:16]}...")

    step("List household documents")
    docs = client.get(f"/households/{HOUSEHOLD_ID}/documents").json()
    for d in docs:
        print(f"  {d['title']}: current v{d['current_version_no']}, {d['version_count']} version(s)")
    assert any(d["id"] == document_id and d["version_count"] == 2 for d in docs), "expected 2 versions"

    step("Full version history")
    detail = client.get(f"/documents/{document_id}").json()
    for v in detail["versions"]:
        print(f"  v{v['version_no']}: {v['filename']} retain_until={v['retain_until']}")

    step("Download v1 and verify sha256 matches recorded hash")
    v1_meta = next(v for v in detail["versions"] if v["version_no"] == 1)
    resp = client.get(f"/documents/{document_id}/versions/1/content")
    resp.raise_for_status()
    downloaded_sha256 = hashlib.sha256(resp.content).hexdigest()
    print(f"recorded sha256:   {v1_meta['sha256']}")
    print(f"downloaded sha256: {downloaded_sha256}")
    assert downloaded_sha256 == v1_meta["sha256"], "downloaded content does not match recorded sha256!"
    print("MATCH")

    step("List audit events for this household")
    events = client.get("/audit/events", params={"household_id": HOUSEHOLD_ID}).json()
    for e in events:
        print(f"  seq={e['seq']:>4} {e['event_type']:<20} actor={e['actor']}")

    step("Verify audit chain integrity")
    verify = client.get("/audit/verify").json()
    print(verify)
    assert verify["valid"] is True, "expected a valid chain before any tampering"

    step("Reconcile v2 (WORM object vs audit-recorded metadata)")
    reconcile = client.post(f"/documents/{document_id}/versions/2/reconcile", params={"deep": "true"}).json()
    print(reconcile)
    assert reconcile["matches"] is True, "expected WORM object to match recorded metadata"

    step("Confirm WORM immutability: attempt to permanently delete v1's object version")
    import boto3
    from botocore.exceptions import ClientError

    s3 = boto3.client(
        "s3",
        endpoint_url=MINIO_ENDPOINT_URL,
        aws_access_key_id=MINIO_ACCESS_KEY,
        aws_secret_access_key=MINIO_SECRET_KEY,
        region_name="us-east-1",
    )
    # Object Lock requires bucket versioning, and a DeleteObject call
    # WITHOUT a VersionId just writes a delete marker (a soft "hide", not
    # a real delete) -- that would succeed regardless of the lock and
    # prove nothing. The real test is deleting the specific locked
    # version, which COMPLIANCE mode must refuse outright.
    head = s3.head_object(Bucket=MINIO_BUCKET, Key=v1_meta["object_key"])
    version_id = head["VersionId"]
    try:
        s3.delete_object(Bucket=MINIO_BUCKET, Key=v1_meta["object_key"], VersionId=version_id)
        print("UNEXPECTED: version delete succeeded -- Object Lock did not prevent it!")
        sys.exit(1)
    except ClientError as exc:
        print(f"version delete correctly denied: {exc.response['Error'].get('Code')} - {exc.response['Error'].get('Message')}")

    print("\nAll steps completed successfully.")
    print("Next: run `make tamper` and re-check GET /audit/verify to see tamper detection in action.")


if __name__ == "__main__":
    main()
