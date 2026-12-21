"""ISBN validation and normalisation.

Canonical form stored in the library is ISBN-13 (digits only). ISBN-10s,
including ones ending in the ``X`` check digit, are converted.
"""

import re

_STRIP = re.compile(r"[\s\-]")


def clean_isbn(raw):
    """Strip separators and uppercase; return '' for empty input."""
    if raw is None:
        return ""
    return _STRIP.sub("", str(raw)).upper()


def _isbn10_checksum_ok(s):
    if len(s) != 10 or not s[:9].isdigit() or not (s[9].isdigit() or s[9] == "X"):
        return False
    total = 0
    for i, ch in enumerate(s):
        digit = 10 if ch == "X" else int(ch)
        total += (10 - i) * digit
    return total % 11 == 0


def _isbn13_checksum_ok(s):
    if len(s) != 13 or not s.isdigit():
        return False
    total = sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(s))
    return total % 10 == 0


def _isbn10_to_13(s):
    core = "978" + s[:9]
    total = sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(core))
    check = (10 - (total % 10)) % 10
    return core + str(check)


def normalize_isbn(raw):
    """Return canonical ISBN-13, or None if the value isn't a valid ISBN."""
    s = clean_isbn(raw)
    if not s:
        return None
    if _isbn13_checksum_ok(s):
        return s
    if _isbn10_checksum_ok(s):
        return _isbn10_to_13(s)
    return None


def is_valid_isbn(raw):
    return normalize_isbn(raw) is not None
