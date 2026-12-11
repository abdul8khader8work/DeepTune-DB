"""Plan-fingerprint helper duplicated for the API layer.

Constitution §1: apps/api MUST NOT import packages/ml-engine. This ~25-line
helper is duplicated here (the canonical copy lives in
packages/ml-engine/src/parsers/fingerprint.py) so the API can compute plan
signatures without a cross-import.

Neither function uses Python hash(): it is per-process salted and would make
signatures irreproducible across runs.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping


def _canonical(plan: Mapping, include_index: bool = False) -> str:
    def walk(node: Mapping) -> list:
        children = node.get("Plans") or []
        return [
            str(node.get("Node Type", "Unknown")),
            str(node.get("Relation Name") or ""),
            str(node.get("Join Type") or "") if include_index else "",
            str(node.get("Index Name") or "") if include_index else "",
            [walk(c) for c in children if isinstance(c, Mapping)],
        ]

    return json.dumps(walk(plan), sort_keys=True, separators=(",", ":"))


def plan_fingerprint(plan: Mapping) -> str:
    """Stable fingerprint of a plan including index names and join types."""
    raw = _canonical(plan, include_index=True).encode()
    return hashlib.blake2b(raw, digest_size=8).hexdigest()


def shape_group_id(plan: Mapping) -> int:
    """Signed int64 grouping id; strips index names and join types."""
    raw = _canonical(plan, include_index=False).encode()
    return int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "big", signed=True)
