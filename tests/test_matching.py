"""Skills matching, grounding checks, loaders and tools. No API key needed."""

from pathlib import Path

import pytest

from agent import MatchSession, load_jobs, read_resume, redact
from agent.grounding import check_bullet, evidence_found
from agent.loaders import jobs_from_csv, jobs_from_text
from agent.skills import compare, find_skills, split_requirements, tier_for
from agent.tools import ToolExecutor
from evals.run_eval import score, spearman

ROOT = Path(__file__).resolve().parent.parent
RESUME = redact(read_resume(ROOT / "sample_data" / "resume_data_analyst.md"))
JOBS = load_jobs(ROOT / "sample_data" / "jobs.csv")


# ---------- skills ----------
def test_find_skills_uses_aliases_and_word_boundaries():
    assert find_skills("Built dashboards in Looker Studio with PostgreSQL and pyspark") >= {
        "Looker Studio", "Dashboards", "SQL", "Spark"}
    assert "Google Sheets" not in find_skills("Maintained spreadsheets")
    assert "Java" not in find_skills("JavaScript developer")
    assert "R" in find_skills("Skills: Python, R, SQL") and "R" not in find_skills("R&D team")


def test_split_requirements_by_heading():
    req, pref = split_requirements("Requirements:\n- SQL\n- Excel\n\nNice to have:\n- Python\n- dbt")
    assert "SQL" in req and "Python" not in req and "dbt" in pref


def test_compare_and_keyword_score():
    c = compare(RESUME, JOBS[0].full_text())  # Junior Data Analyst
    assert "Tableau" in c.missing_required and "SQL" in c.matched_required
    assert 0 <= c.keyword_score <= 100
    assert compare("nothing relevant", "no skills here").keyword_score == 50


def test_tiers():
    assert [tier_for(s) for s in (90, 75, 74, 50, 49)] == ["strong", "strong", "possible", "possible", "stretch"]


# ---------- grounding ----------
def test_grounded_bullet_passes():
    bullet = "Built 4 Looker Studio dashboards that regional managers used to track sales and stock-outs."
    evidence = "Built 4 Looker Studio dashboards for regional managers tracking sales, returns and stock-outs."
    assert check_bullet(bullet, evidence, RESUME) == []


def test_invented_skill_is_caught():
    bullet = "Built Tableau dashboards for regional managers."
    problems = check_bullet(bullet, "Built 4 Looker Studio dashboards for regional managers", RESUME)
    assert any("Tableau" in p for p in problems)


def test_made_up_evidence_is_caught():
    assert not evidence_found("Led a team of 12 data scientists at a bank", RESUME)
    assert evidence_found("Wrote SQL in BigQuery to build a weekly sales dataset", RESUME)


# ---------- loaders ----------
def test_csv_loader_is_flexible_about_column_names():
    jobs = jobs_from_csv("Job Title,Employer,Job Description,Status\nAnalyst,Acme,Need SQL,applied\n,,,\n")
    assert len(jobs) == 1 and jobs[0].title == "Analyst" and jobs[0].company == "Acme"
    assert jobs[0].extra == {"Status": "applied"}


def test_pasted_jobs_split_on_dashes():
    jobs = jobs_from_text("Data Analyst at Acme\nNeed SQL\n---\nML Engineer\nNeed PyTorch")
    assert [(j.job_id, j.title, j.company) for j in jobs] == [("J1", "Data Analyst", "Acme"),
                                                              ("J2", "ML Engineer", "Unknown company")]


def test_sample_jobs_load():
    assert len(JOBS) == 8 and all(j.description for j in JOBS)


# ---------- tools ----------
def _executor():
    return ToolExecutor(MatchSession(RESUME, JOBS))


def test_list_read_and_compare_tools():
    ex = _executor()
    out, err = ex.run("list_jobs", {})
    assert not err and '"job_id": "J8"' in out and "keyword_score" in out
    out, err = ex.run("read_job", {"job_id": "j2"})
    assert not err and "Orbitly" in out
    out, err = ex.run("read_job", {"job_id": "J99"})
    assert err and "Valid ids" in out
    out, err = ex.run("read_resume", {})
    assert not err and "[EMAIL]" in out and "jordan.lee" not in out


def _submit(ex, bullets, score=82):
    return ex.run("submit_assessment", {
        "job_id": "J1", "fit_score": score, "summary": "Good fit.", "matched_skills": ["SQL"],
        "missing_skills": ["Tableau"], "gap_plan": [{"skill": "Tableau", "suggestion": "Rebuild a dashboard"}],
        "tailored_bullets": bullets,
    })


def test_submit_rejects_ungrounded_bullets_then_accepts_fix():
    ex = _executor()
    out, err = _submit(ex, [{"bullet": "Built Tableau dashboards for 120 stores",
                             "resume_evidence": "Built 4 Looker Studio dashboards for regional managers"}])
    assert err and "Tableau" in out and not ex.assessments
    out, err = _submit(ex, [{"bullet": "Built 4 Looker Studio dashboards for regional managers",
                             "resume_evidence": "Built 4 Looker Studio dashboards for regional managers"}])
    assert not err and ex.assessments["J1"].tier == "strong" and "Not assessed yet" in out


@pytest.mark.parametrize("bad", [-1, 101, "high"])
def test_submit_rejects_bad_scores(bad):
    out, err = _submit(_executor(), [{"bullet": "x", "resume_evidence": "y"}], score=bad)
    assert err


def test_unknown_tool_and_bad_args():
    ex = _executor()
    assert ex.run("delete_everything", {})[1]
    assert ex.run("read_job", {"nope": 1})[1]


# ---------- eval maths ----------
def test_spearman_and_score():
    assert spearman([1, 2, 3], [1, 2, 3]) == pytest.approx(1)
    assert spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1)
    rows = [{"tier": "strong", "s": 90}, {"tier": "stretch", "s": 60}, {"tier": "possible", "s": 55}]
    result = score(rows, "s")
    assert result["tier_accuracy"] == pytest.approx(0.667, abs=1e-3) and result["within_one_tier"] == 1.0
