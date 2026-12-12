"""The tools the agent can call, and the code that runs them.

Tool definitions use the Anthropic format; gemini_agent.py converts them for Gemini, so both
providers get exactly the same tools.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from .grounding import check_bullet
from .loaders import Job
from .skills import compare, find_skills, tier_for

TOOLS = [
    {
        "name": "list_jobs",
        "description": "List every job post loaded in this session with its id, title, company and a quick "
                       "keyword-match score (0-100). Start here.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "read_resume",
        "description": "Read the candidate's resume. Personal details are already replaced with placeholders "
                       "such as [EMAIL]; don't try to guess them.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "read_job",
        "description": "Read the full text of one job post.",
        "input_schema": {
            "type": "object",
            "properties": {"job_id": {"type": "string", "description": "Id from list_jobs, e.g. J3"}},
            "required": ["job_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "compare_skills",
        "description": "Keyword comparison of the resume and one job: required and preferred skills the job "
                       "names, which the resume shows, which are missing, and a keyword score. It is a "
                       "starting point only: it can't see related experience, seniority or domain fit.",
        "input_schema": {
            "type": "object",
            "properties": {"job_id": {"type": "string"}},
            "required": ["job_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "submit_assessment",
        "description": "Record your final assessment of one job. Each tailored bullet must quote the resume "
                       "line it is based on in resume_evidence, and must not mention any skill the resume "
                       "doesn't show. If a bullet fails that check you get an error: fix it and submit again.",
        "input_schema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string"},
                "fit_score": {"type": "integer", "description": "0-100. 75+ strong, 50-74 possible, under 50 stretch."},
                "summary": {"type": "string", "description": "Two or three sentences on why this score."},
                "matched_skills": {"type": "array", "items": {"type": "string"}},
                "missing_skills": {"type": "array", "items": {"type": "string"},
                                   "description": "Requirements the resume doesn't show, most important first."},
                "gap_plan": {
                    "type": "array",
                    "description": "For the top missing skills: a concrete way to close or address the gap.",
                    "items": {
                        "type": "object",
                        "properties": {"skill": {"type": "string"}, "suggestion": {"type": "string"}},
                        "required": ["skill", "suggestion"],
                    },
                },
                "tailored_bullets": {
                    "type": "array",
                    "description": "2-4 resume bullets rewritten for this job, using only real experience.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "bullet": {"type": "string"},
                            "resume_evidence": {"type": "string", "description": "The resume text it is based on, quoted."},
                        },
                        "required": ["bullet", "resume_evidence"],
                    },
                },
            },
            "required": ["job_id", "fit_score", "summary", "matched_skills", "missing_skills", "tailored_bullets"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class Assessment:
    job_id: str
    title: str
    company: str
    fit_score: int
    tier: str
    keyword_score: int
    summary: str
    matched_skills: list[str]
    missing_skills: list[str]
    gap_plan: list[dict] = field(default_factory=list)
    tailored_bullets: list[dict] = field(default_factory=list)
    url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class MatchSession:
    """The resume and jobs for one run. Holds the redacted resume only."""

    def __init__(self, resume_text: str, jobs: list[Job]):
        self.resume_text = resume_text
        self.resume_skills = find_skills(resume_text)
        self.jobs = {job.job_id: job for job in jobs}


class ToolExecutor:
    def __init__(self, session: MatchSession, assessments: dict[str, Assessment] | None = None):
        self.session = session
        # Shared across questions, so a follow-up can update one job without redoing the rest.
        self.assessments = assessments if assessments is not None else {}

    def run(self, name: str, args: dict) -> tuple[str, bool]:
        """Run one tool. Returns (output, is_error). Errors go back to the model so it can fix them."""
        try:
            handler = getattr(self, f"_tool_{name}", None)
            if handler is None:
                return f"Unknown tool: {name}", True
            return handler(**args), False
        except ToolError as exc:
            return str(exc), True
        except TypeError as exc:
            return f"Bad arguments for {name}: {exc}", True

    def _job(self, job_id: str) -> Job:
        job = self.session.jobs.get(str(job_id).strip().upper())
        if job is None:
            raise ToolError(f"No job with id {job_id!r}. Valid ids: {', '.join(self.session.jobs)}")
        return job

    def _tool_list_jobs(self) -> str:
        rows = []
        for job in self.session.jobs.values():
            row = job.summary()
            row["keyword_score"] = compare(self.session.resume_text, job.full_text()).keyword_score
            row["assessed"] = job.job_id in self.assessments
            rows.append(row)
        return json.dumps(rows, indent=1)

    def _tool_read_resume(self) -> str:
        return self.session.resume_text

    def _tool_read_job(self, job_id: str) -> str:
        return self._job(job_id).full_text()

    def _tool_compare_skills(self, job_id: str) -> str:
        job = self._job(job_id)
        return json.dumps(compare(self.session.resume_text, job.full_text()).to_dict(), indent=1)

    def _tool_submit_assessment(self, job_id: str, fit_score: int, summary: str, matched_skills: list,
                                missing_skills: list, tailored_bullets: list, gap_plan: list | None = None) -> str:
        job = self._job(job_id)
        try:
            score = int(fit_score)
        except (TypeError, ValueError):
            raise ToolError("fit_score must be a whole number from 0 to 100.")
        if not 0 <= score <= 100:
            raise ToolError("fit_score must be from 0 to 100.")
        if not 1 <= len(tailored_bullets) <= 4:
            raise ToolError("Give between 1 and 4 tailored_bullets.")
        failures = []
        for i, item in enumerate(tailored_bullets, start=1):
            problems = check_bullet(item.get("bullet", ""), item.get("resume_evidence", ""),
                                    self.session.resume_text, self.session.resume_skills)
            if problems:
                failures.append(f"Bullet {i} ({item.get('bullet', '')[:60]}...): " + "; ".join(problems))
        if failures:
            raise ToolError("Not recorded. These bullets aren't grounded in the resume:\n- " + "\n- ".join(failures)
                            + "\nRewrite them using only what the resume says, then submit again.")
        self.assessments[job.job_id] = Assessment(
            job_id=job.job_id, title=job.title, company=job.company, fit_score=score, tier=tier_for(score),
            keyword_score=compare(self.session.resume_text, job.full_text()).keyword_score,
            summary=summary.strip(), matched_skills=list(matched_skills), missing_skills=list(missing_skills),
            gap_plan=list(gap_plan or []), tailored_bullets=list(tailored_bullets), url=job.url,
        )
        left = [j for j in self.session.jobs if j not in self.assessments]
        return f"Recorded {job.job_id}: {score}/100 ({tier_for(score)}). " + (
            f"Not assessed yet: {', '.join(left)}." if left else "All jobs are assessed.")


class ToolError(Exception):
    pass
