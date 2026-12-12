"""Remove personal details from a resume before any of it is sent to a model.

The agent only needs skills and experience to judge fit, so contact details, links and any
words you list (your name, a current employer) are replaced with placeholders first.
"""

from __future__ import annotations

import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin\.com|github\.com|gitlab\.com)/\S+", re.IGNORECASE)
# Phone numbers: optional +country code, then 9 or more digits with spaces, dots, dashes or brackets.
PHONE = re.compile(r"(?<![\w/])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,5}\)[\s.-]?)?\d[\d\s.-]{6,}\d(?![\w/])")
# A street address line such as "12 Maple Street" or "221B Baker St, Apt 4".
STREET = re.compile(
    r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][\w.]*\s){1,4}(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Boulevard|Blvd|"
    r"Way|Court|Ct|Place|Pl|Nagar|Main|Cross)\b\.?[^\n]*")
YEAR_RANGE = re.compile(r"^(?:19|20)\d{2}\s*[-–]\s*(?:(?:19|20)\d{2}|present)$", re.IGNORECASE)


def guess_name(text: str) -> str | None:
    """The first short line of a resume is usually the person's name."""
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if not line:
            continue
        words = line.split()
        if 1 < len(words) <= 4 and all(w[:1].isupper() for w in words) and not any(c.isdigit() for c in line):
            return line
        return None
    return None


def redact(text: str, extra_terms: list[str] | None = None, hide_name: bool = True) -> str:
    """Return `text` with contact details and the given terms replaced by placeholders."""
    terms = [t.strip() for t in (extra_terms or []) if t and t.strip()]
    if hide_name:
        name = guess_name(text)
        if name:
            terms.append(name)
            terms.extend(part for part in name.split() if len(part) > 2)  # "Jordan" on its own too
    out = EMAIL.sub("[EMAIL]", text)
    out = URL.sub("[LINK]", out)
    out = STREET.sub("[ADDRESS]", out)

    def _phone(match: re.Match) -> str:
        value = match.group(0)
        if YEAR_RANGE.match(value.strip()) or sum(c.isdigit() for c in value) < 9:
            return value  # "2021 - 2024" is a date range, not a phone number
        return "[PHONE]"

    out = PHONE.sub(_phone, out)
    for term in sorted(set(terms), key=len, reverse=True):
        out = re.sub(r"\b" + re.escape(term) + r"\b", "[REDACTED]", out, flags=re.IGNORECASE)
    return out


def find_personal_details(text: str) -> list[str]:
    """Contact details still present in `text`: used by tests and the repo's privacy check."""
    hits = EMAIL.findall(text)
    hits += [m.group(0) for m in PHONE.finditer(text) if sum(c.isdigit() for c in m.group(0)) >= 9
             and not YEAR_RANGE.match(m.group(0).strip())]
    return hits
