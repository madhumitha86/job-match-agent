"""Turn the agent's assessments into a table or a Markdown report."""

from __future__ import annotations

import pandas as pd

from .agent import AgentResult
from .tools import Assessment


def to_dataframe(assessments: list[Assessment]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "Fit": a.fit_score,
            "Tier": a.tier,
            "Role": a.title,
            "Company": a.company,
            "Keyword score": a.keyword_score,
            "Top gaps": ", ".join(a.missing_skills[:3]),
            "Link": a.url or None,
            "Id": a.job_id,
        }
        for a in assessments
    ])


def to_markdown(result: AgentResult) -> str:
    lines = ["# Job match report", "", result.answer, ""]
    for a in result.assessments:
        lines += [f"## {a.fit_score}/100 ({a.tier}): {a.title} at {a.company}", "", a.summary, ""]
        if a.matched_skills:
            lines.append("**Matches:** " + ", ".join(a.matched_skills))
        if a.missing_skills:
            lines.append("**Gaps:** " + ", ".join(a.missing_skills))
        if a.gap_plan:
            lines += ["", "**How to close the gaps:**"] + [f"- {g['skill']}: {g['suggestion']}" for g in a.gap_plan]
        if a.tailored_bullets:
            lines += ["", "**Tailored resume bullets:**"] + [f"- {b['bullet']}" for b in a.tailored_bullets]
        lines.append("")
    return "\n".join(lines)
