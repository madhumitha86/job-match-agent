"""Job search, the seen-jobs memory, the email digest and find_jobs.py, all offline."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import find_jobs
from agent import read_resume, redact
from agent.emailer import digest_html, digest_subject, digest_text, send_email
from agent.search import SeenJobs, html_to_text, search_adzuna, search_jobs, search_remotive, shortlist
from agent.tools import Assessment

ROOT = Path(__file__).resolve().parent.parent
RESUME = redact(read_resume(ROOT / "sample_data" / "resume_data_analyst.md"))

REMOTIVE = {"jobs": [
    {"id": 1, "url": "https://remotive.com/remote-jobs/data/1", "title": "Data Analyst", "company_name": "Acme",
     "candidate_required_location": "Worldwide", "publication_date": "2026-12-13",
     "description": "<p>We need <b>SQL</b>, Python and Looker.</p><ul><li>BigQuery</li></ul>"},
    {"id": 2, "url": "https://remotive.com/remote-jobs/dev/2", "title": "Senior iOS Engineer", "company_name": "Appco",
     "description": "<p>Swift and UIKit.</p>"},
    {"id": 3, "url": "u", "title": "Data Analyst", "company_name": "ACME", "description": "duplicate of 1"},
]}
ADZUNA = {"results": [
    {"id": "77", "title": "<strong>BI</strong> Analyst", "company": {"display_name": "Bluepeak"},
     "location": {"display_name": "Bengaluru"}, "redirect_url": "https://adzuna.example/77",
     "description": "Power BI, SQL, stakeholder reporting...", "created": "2026-12-12T10:00:00Z"},
]}


def fake_fetch(url):
    return REMOTIVE if "remotive.com" in url else ADZUNA


def test_html_to_text():
    assert html_to_text("<p>A &amp; B</p><ul><li>one</li></ul>") == "A & B\n- one"


def test_remotive_parsing_keeps_source_and_link():
    jobs = search_remotive("data", fetch=fake_fetch)
    assert jobs[0].title == "Data Analyst" and "SQL" in jobs[0].description and "<" not in jobs[0].description
    assert jobs[0].extra["source"] == "Remotive" and jobs[0].url.startswith("https://remotive.com")


def test_adzuna_needs_a_key(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    assert search_adzuna("bi", fetch=fake_fetch) == []
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key")
    urls = []
    jobs = search_adzuna("bi", where="Bengaluru", fetch=lambda u: urls.append(u) or ADZUNA)
    assert jobs[0].title == "BI Analyst" and jobs[0].company == "Bluepeak" and "/jobs/in/search/1" in urls[0]


def test_search_dedupes_and_survives_a_failing_source(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key")

    def flaky(url):
        if "adzuna" in url:
            raise TimeoutError("down")
        return REMOTIVE

    failed = []
    jobs = search_jobs(["data", "analyst"], fetch=flaky, on_error=lambda s, e: failed.append(s))
    assert [j.title for j in jobs] == ["Data Analyst", "Senior iOS Engineer"]  # same job found twice, kept once
    assert failed == ["adzuna", "adzuna"]


def test_shortlist_ranks_by_keywords_and_assigns_ids():
    jobs = shortlist(search_jobs(["data"], fetch=fake_fetch, sources=("remotive",)), RESUME, top=1)
    assert [(j.job_id, j.title) for j in jobs] == [("J1", "Data Analyst")]


def test_seen_jobs_are_remembered(tmp_path):
    jobs = search_jobs(["data"], fetch=fake_fetch, sources=("remotive",))
    seen = SeenJobs(tmp_path / "seen.json")
    seen.add(jobs[:1])
    assert [j.title for j in SeenJobs(tmp_path / "seen.json").new_only(jobs)] == ["Senior iOS Engineer"]


def _assessment(score=82, job_id="J1"):
    return Assessment(job_id=job_id, title="Data <Analyst>", company="Acme", fit_score=score, tier="strong",
                      keyword_score=70, summary="Strong SQL match.", matched_skills=["SQL"], missing_skills=["dbt"],
                      tailored_bullets=[{"bullet": "Wrote SQL in BigQuery", "resume_evidence": "Wrote SQL in BigQuery"}],
                      url="https://remotive.com/remote-jobs/data/1")


def test_digest_formats_credit_the_source_and_escape_html():
    a = [_assessment()]
    assert digest_subject(a).endswith("1 new, 1 strong")
    text = digest_text(a, "Top pick: Acme.", {"J1": "Remotive"})
    assert "82/100 (strong)" in text and "(via Remotive)" in text and "Gaps: dbt" in text
    body = digest_html(a, "", {"J1": "Remotive"})
    assert "Data &lt;Analyst&gt;" in body and "via Remotive" in body and 'href="https://remotive.com' in body


class FakeSMTP:
    sent = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        self.user = user

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def test_send_email_builds_text_and_html():
    FakeSMTP.sent = []
    settings = {"host": "h", "port": 465, "user": "me@example.com", "password": "app-pass", "to": "me@example.com"}
    send_email("Subject", "plain", "<b>html</b>", settings, smtp_factory=FakeSMTP)
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "me@example.com" and msg.is_multipart() and "app-pass" not in msg.as_string()


def test_send_email_explains_missing_settings():
    with pytest.raises(RuntimeError, match="SMTP_USER"):
        send_email("s", "t", "h", {"host": "h", "port": 1, "user": "", "password": "", "to": ""})


def test_find_jobs_end_to_end_prints_no_personal_data(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(find_jobs, "MY_DATA", tmp_path)
    monkeypatch.setattr(find_jobs, "search_jobs",
                        lambda *a, **k: search_jobs(["data"], fetch=fake_fetch, sources=("remotive",)))

    class FakeAgent:
        def __init__(self, session):
            self.session = session

        def ask(self, task):
            ids = list(self.session.jobs)
            assessed = [_assessment(85, ids[0])] + [_assessment(20, i) for i in ids[1:]]
            return SimpleNamespace(answer="Acme is your best match.", assessments=assessed)

    monkeypatch.setattr(find_jobs, "create_agent", FakeAgent)
    sent = []
    monkeypatch.setattr(find_jobs, "send_email", lambda *a: sent.append(a))
    monkeypatch.setattr(sys, "argv", ["find_jobs.py", "--sample", "--query", "data"])
    assert find_jobs.main() == 0
    out = capsys.readouterr().out
    assert "Found 2 job(s), 2 new" in out and "Digest emailed" in out
    assert "Acme" not in out and "BigQuery" not in out  # counts only, safe for CI logs
    assert sent and "85/100" in sent[0][1]
    # Second run: both jobs were already sent.
    assert find_jobs.main() == 0
    assert "Nothing new to send" in capsys.readouterr().out and len(sent) == 1
