from __future__ import annotations

import difflib


def suggest(word: str, options) -> str | None:
    got = difflib.get_close_matches(str(word), [str(o) for o in options], n=1, cutoff=0.6)
    return f"did you mean {got[0]!r}?" if got else None
