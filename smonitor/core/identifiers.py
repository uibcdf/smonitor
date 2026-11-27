from __future__ import annotations


def new_identifier() -> str:
    """Return an opaque identifier for a run or session."""
    from uuid import uuid4

    return uuid4().hex
