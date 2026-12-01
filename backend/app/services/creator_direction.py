"""Reading the creator's direction from "Notes for the AI"."""

import re
from typing import Optional

# "Title: "X"", "title should be 'X'", "I want the title “X”", "Use this title - "X"".
# A quoted title is required, so plain requests like "make the title punchier" don't match.
_TITLE_RE = re.compile(
    # The quote must follow "title" directly or via a connector ("title:", "title is", "title should be"…),
    # so "keep the title short, mention 'TECH20'" doesn't read TECH20 as the title.
    r"\btitle\b\s*(?:(?:should|must|will|to|has\s+to|needs\s+to)\s+be\b|is\b|as\b|like\b|=|:|-|–|—)?\s*"
    r"(?:\"(?P<a>[^\"\n]{3,150})\"|“(?P<b>[^”\n]{3,150})”|'(?P<c>[^'\n]{3,150})'|‘(?P<d>[^’\n]{3,150})’)",
    re.IGNORECASE,
)


def extract_requested_title(notes: Optional[str]) -> Optional[str]:
    """The exact title the creator asked for (in quotes), or None."""
    match = _TITLE_RE.search(notes or "")
    if not match:
        return None
    title = next(g for g in match.group("a", "b", "c", "d") if g)
    return title.strip() or None


def normalize_title(title: str) -> str:
    return " ".join((title or "").split()).casefold()
