"""Unit tests for canonical_json's field-shape and null-handling behavior."""

from __future__ import annotations

import json

from app.db.audit_repo import canonical_json


def test_missing_fields_become_explicit_null():
    out = json.loads(canonical_json({"seq": 1}))
    assert out["household_id"] is None
    assert out["document_id"] is None
    assert out["payload"] is None


def test_keys_are_sorted():
    out = canonical_json({"seq": 1, "actor": "x", "event_type": "y"})
    keys_in_output = list(json.loads(out).keys())
    assert keys_in_output == sorted(keys_in_output)


def test_extra_fields_not_in_the_hashed_set_are_ignored():
    a = canonical_json({"seq": 1, "unexpected_field": "should not affect hash"})
    b = canonical_json({"seq": 1})
    assert a == b


def test_nested_payload_dict_is_recursively_normalized():
    out = canonical_json({"seq": 1, "payload": {"z": 1, "a": {"y": 2, "x": 1}}})
    parsed = json.loads(out)
    assert parsed["payload"] == {"z": 1, "a": {"y": 2, "x": 1}}
    # sorted-key serialization means nested dicts serialize identically
    # regardless of original insertion order
    reordered = canonical_json({"seq": 1, "payload": {"a": {"x": 1, "y": 2}, "z": 1}})
    assert out == reordered
