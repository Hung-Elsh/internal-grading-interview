"""Text helpers shared by services and the seed loader."""

import re
import unicodedata

# Letters that do not decompose under NFKD (e.g. Vietnamese đ).
_TRANSLITERATE = str.maketrans({"đ": "d", "Đ": "D", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L"})


def slugify(value: str) -> str:
    """ASCII, lowercase, hyphen-separated: 'Phạm Đức Anh' -> 'pham-duc-anh'."""
    decomposed = unicodedata.normalize("NFKD", value.translate(_TRANSLITERATE))
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")


LIKE_ESCAPE = "\\"


def like_pattern(term: str) -> str:
    """Substring pattern for ILIKE ... ESCAPE LIKE_ESCAPE: % _ and the escape char in `term` match literally."""
    escaped = term.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2).replace("%", LIKE_ESCAPE + "%").replace("_", LIKE_ESCAPE + "_")
    return f"%{escaped}%"
