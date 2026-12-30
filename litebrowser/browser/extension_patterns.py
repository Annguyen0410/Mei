"""GreasyMonkey-style URL matching for local user-script extensions.

The parser and matcher live in :mod:`litebrowser.core.userscript_header` so the
services layer (userscript manager) and this browser loader share one source
of truth.  This module keeps the historical import path used by the load path
and tests.
"""

from __future__ import annotations

from litebrowser.core.userscript_header import (
    MAX_SCRIPT_BYTES,
    parse_user_script_details,
    parse_user_script_metadata,
    script_matches,
    url_matches_pattern,
    validate_match_pattern,
)

__all__ = [
    "MAX_SCRIPT_BYTES",
    "parse_user_script_details",
    "parse_user_script_metadata",
    "script_matches",
    "url_matches_pattern",
    "validate_match_pattern",
]
