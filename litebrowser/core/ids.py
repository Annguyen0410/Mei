"""Typed, validated handles for identity strings (R9).

``profile-id`` and ``workspace-id`` were plain, interchangeable strings across
``core``/``services``. These NewType handles keep the JSON shapes unchanged
(they ARE strings at runtime) but make the two identities distinct to a type
checker, and every construction site validates the shape instead of trusting
whatever a file or caller supplied.

Migration is deliberately incremental: call sites adopt
``parse_workspace_id`` / ``parse_profile_id`` file by file (the R11 pyright
rollout makes the remaining swaps mechanical).
"""
from __future__ import annotations

import re
from typing import NewType

WorkspaceId = NewType("WorkspaceId", str)
ProfileId = NewType("ProfileId", str)

# One conservative shape for both: no path separators, no whitespace, bounded,
# and never dot-led (so ".." and ".hidden" cannot masquerade as ids).
_ID_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,63}$")


def _parse(value: object, what: str) -> str:
    text = str(value or "").strip()
    if not _ID_RE.match(text):
        raise ValueError(f"Malformed {what}: {value!r}")
    return text


def parse_workspace_id(value: object) -> WorkspaceId:
    """Validate and wrap a workspace id."""
    return WorkspaceId(_parse(value, "workspace id"))


def parse_profile_id(value: object) -> ProfileId:
    """Validate and wrap a profile id."""
    return ProfileId(_parse(value, "profile id"))
