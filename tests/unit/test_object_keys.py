"""Unit tests for the WORM object key scheme."""

from __future__ import annotations

import uuid

from app.storage.keys import build_object_key, sanitize_filename

DOC_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")


def test_build_object_key_format():
    key = build_object_key(household_id="HH-1001", document_id=DOC_ID, version_no=1, sha256="a" * 64, filename="statement.pdf")
    assert key == f"HH-1001/{DOC_ID}/v1/{'a' * 64}-statement.pdf"


def test_build_object_key_never_reuses_across_versions():
    key1 = build_object_key(household_id="HH-1001", document_id=DOC_ID, version_no=1, sha256="a" * 64, filename="f.pdf")
    key2 = build_object_key(household_id="HH-1001", document_id=DOC_ID, version_no=2, sha256="a" * 64, filename="f.pdf")
    assert key1 != key2


def test_sanitize_filename_strips_path_traversal():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\Users\\me\\statement.pdf") == "statement.pdf"


def test_sanitize_filename_replaces_unsafe_characters():
    result = sanitize_filename("state ment (final)!!.pdf")
    assert " " not in result
    assert "(" not in result
    assert "!" not in result


def test_sanitize_filename_truncates_long_names():
    long_name = "a" * 500 + ".pdf"
    result = sanitize_filename(long_name)
    assert len(result) <= 180


def test_sanitize_filename_never_returns_empty():
    assert sanitize_filename("...") != ""
    assert sanitize_filename("") == "document"
