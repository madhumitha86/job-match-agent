"""Find live job posts from free, official job APIs (no scraping).

Sources:
  - Remotive (remote jobs, no key). Terms: link back to the job on Remotive and name it as the
    source, fetch at most about 4 times a day, and don't re-post the jobs elsewhere.
    https://github.com/remotive-com/remote-jobs-api
  - Adzuna (jobs in many countries, free key from developer.adzuna.com). Used only when
    ADZUNA_APP_ID and ADZUNA_APP_KEY are set. Its descriptions are short snippets.

Every job keeps its source and link so the digest can credit it.
"""

from __future__ import annotations

import html
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from .loaders import Job
from .skills import compare

USER_AGENT = "job-match-agent/1.0 (personal job search)"
Fetch = Callable[[str], dict]


def http_get_json(url: str, timeout: float = 30) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def html_to_text(value: str) -> str:
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", value or "")
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def search_remotive(query: str, limit: int = 30, fetch: Fetch = http_get_json) -> list[Job]:
    url = "https://remotive.com/api/remote-jobs?" + urllib.parse.urlencode({"search": query, "limit": limit})
    jobs = []
    for item in fetch(url).get("jobs", [])[:limit]:
        jobs.append(Job(
            job_id="", title=item.get("title", "").strip(), company=item.get("company_name", "").strip(),
            description=html_to_text(item.get("description", "")),
            location=item.get("candidate_required_location") or "Remote", url=item.get("url", ""),
            extra={"source": "Remotive", "source_id": f"remotive:{item.get('id')}",
                   "posted": item.get("publication_date", ""), "salary": item.get("salary", "")},
        ))
    return jobs


def search_adzuna(query: str, where: str = "", country: str = "in", limit: int = 30, max_days_old: int = 7,
                  fetch: Fetch = http_get_json) -> list[Job]:
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        return []
    params = {"app_id": app_id, "app_key": app_key, "what": query, "results_per_page": min(limit, 50),
              "max_days_old": max_days_old, "content-type": "application/json"}
    if where:
        params["where"] = where
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1?" + urllib.parse.urlencode(params)
    jobs = []
    for item in fetch(url).get("results", [])[:limit]:
        jobs.append(Job(
            job_id="", title=html_to_text(item.get("title", "")), company=(item.get("company") or {}).get("display_name", ""),
            description=html_to_text(item.get("description", "")),
            location=(item.get("location") or {}).get("display_name", ""), url=item.get("redirect_url", ""),
            extra={"source": "Adzuna", "source_id": f"adzuna:{item.get('id')}", "posted": item.get("created", "")},
        ))
    return jobs


def search_jobs(queries: list[str], where: str = "", country: str = "in", per_query: int = 30,
                sources: tuple[str, ...] = ("remotive", "adzuna"), fetch: Fetch = http_get_json,
                on_error: Callable[[str, Exception], None] | None = None) -> list[Job]:
    """Search every source for every query, and drop duplicates (same source id, or same title and company)."""
    found: list[Job] = []
    for query in queries:
        for source in sources:
            try:
                if source == "remotive":
                    found += search_remotive(query, per_query, fetch)
                elif source == "adzuna":
                    found += search_adzuna(query, where, country, per_query, fetch=fetch)
            except Exception as exc:  # one source being down shouldn't stop the digest
                if on_error:
                    on_error(source, exc)
    unique, seen = [], set()
    for job in found:
        keys = {job.extra.get("source_id"), (job.title.lower(), job.company.lower())}
        if keys & seen or not job.description:
            continue
        seen |= keys
        unique.append(job)
    return unique


def shortlist(jobs: list[Job], resume_text: str, top: int) -> list[Job]:
    """Keep the `top` jobs with the best keyword score, and give them ids J1, J2, ... for the agent.

    Pre-ranking keeps model calls (and free-tier quota) low: the agent only assesses the shortlist.
    """
    scored = sorted(jobs, key=lambda j: -compare(resume_text, j.full_text()).keyword_score)[:top]
    for i, job in enumerate(scored, start=1):
        job.job_id = f"J{i}"
    return scored


class SeenJobs:
    """Ids of jobs already emailed, so each digest only has new ones. Stored in my_data/ (git-ignored)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.ids: set[str] = set(json.loads(self.path.read_text())) if self.path.exists() else set()

    @staticmethod
    def key(job: Job) -> str:
        return job.extra.get("source_id") or f"{job.title}|{job.company}".lower()

    def new_only(self, jobs: list[Job]) -> list[Job]:
        return [j for j in jobs if self.key(j) not in self.ids]

    def add(self, jobs: list[Job]) -> None:
        self.ids |= {self.key(j) for j in jobs}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(sorted(self.ids)))
