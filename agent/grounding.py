"""Check that drafted resume bullets only use experience that is really on the resume.

An LLM asked to "tailor a resume" will happily invent a Tableau dashboard you never built.
Every bullet the agent submits must quote the resume line it is based on, and must not name a
skill the resume doesn't show. Bullets that fail go back to the agent as an error to fix.
"""

from __future__ import annotations

import re

from .skills import find_skills


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9%$]+", " ", text.lower()).strip()


def evidence_found(evidence: str, resume_text: str, min_overlap: float = 0.8) -> bool:
    """True if `evidence` is (nearly) a quote from the resume.

    An exact match after normalising case and punctuation passes. Otherwise at least 80% of the
    evidence's words must appear, in order, in one resume line, which allows a trimmed quote.
    """
    ev = _norm(evidence)
    if not ev:
        return False
    if ev in _norm(resume_text):
        return True
    ev_words = ev.split()
    for line in resume_text.splitlines():
        words = _norm(line).split()
        i = hits = 0
        for w in ev_words:
            try:
                i = words.index(w, i) + 1
                hits += 1
            except ValueError:
                continue
        if ev_words and hits / len(ev_words) >= min_overlap:
            return True
    return False


def check_bullet(bullet: str, evidence: str, resume_text: str, resume_skills: set[str] | None = None) -> list[str]:
    """Problems with one tailored bullet. An empty list means it is grounded in the resume."""
    resume_skills = resume_skills if resume_skills is not None else find_skills(resume_text)
    problems = []
    invented = sorted(find_skills(bullet) - resume_skills)
    if invented:
        problems.append(f"mentions {', '.join(invented)}, which the resume doesn't show")
    if not evidence_found(evidence, resume_text):
        problems.append("its resume_evidence is not a quote from the resume")
    return problems
