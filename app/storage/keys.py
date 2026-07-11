"""Object key scheme for WORM-stored documents.

Keys are household-scoped and version-addressed, and embed the content
sha256 so the key is self-verifying and never reused across versions:

    {household_id}/{document_id}/v{version_no}/{sha256}-{filename}

Immutability is enforced by Object Lock, not by the key scheme -- but a
new version never reuses a prior version's key either way, since
``version_no`` always increments.
"""

from __future__ import annotations

import re
import uuid

_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    """Strip path separators and collapse anything outside a conservative
    safe set, so the filename segment can never escape its key prefix or
    contain control characters."""
    name = filename.strip().replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_CHARS.sub("_", name)
    return name[:180] or "document"


def build_object_key(
    *, household_id: str, document_id: uuid.UUID, version_no: int, sha256: str, filename: str
) -> str:
    safe_name = sanitize_filename(filename)
    return f"{household_id}/{document_id}/v{version_no}/{sha256}-{safe_name}"
