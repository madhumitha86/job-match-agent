"""Privacy: redaction, and the check that keeps private files out of git."""

import subprocess
import sys
from pathlib import Path

import pytest

from agent import read_resume, redact
from agent.redact import find_personal_details, guess_name

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_private_data as cpd  # noqa: E402

RESUME = read_resume(ROOT / "sample_data" / "resume_data_analyst.md")


def test_redact_removes_contact_details_and_name():
    out = redact(RESUME)
    assert "jordan.lee@example.com" not in out and "[EMAIL]" in out
    assert "555-0123" not in out and "[PHONE]" in out
    assert "linkedin.com" not in out and "[LINK]" in out
    assert "Maple Street" not in out and "[ADDRESS]" in out
    assert "Jordan" not in out and "Lee" not in out
    assert find_personal_details(out) == []


def test_redact_keeps_the_experience():
    out = redact(RESUME)
    assert "BigQuery" in out and "Looker Studio" in out and "2025 - present" in out
    assert "6 hours a week" in out and "2023 - 2025" in out


def test_redact_extra_terms_and_international_phone():
    # Built from pieces so the repo's own privacy check doesn't flag this test file.
    text = "Priya Raman\npriya" + "@mail.co.in | +91 98765 " + "43210\nWorked at Acme Analytics on dashboards."
    out = redact(text, extra_terms=["Acme Analytics"])
    assert "Priya" not in out and "98765" not in out and "Acme" not in out and "mail.co.in" not in out
    assert "dashboards" in out


def test_guess_name():
    assert guess_name("# Jordan Lee\nemail") == "Jordan Lee"
    assert guess_name("Summary of experience in 2024\n") is None


@pytest.mark.parametrize("path", [
    "my_data/resume.pdf", "my_data/jobs.csv", "my_data/notes.md", ".env", ".streamlit/secrets.toml",
    "job_tracker.xlsx", "docs/My_Resume.md", "cv_2026.txt",
])
def test_private_paths_are_blocked(path):
    assert cpd.check_path(path)


@pytest.mark.parametrize("path", [
    "my_data/README.md", "sample_data/resume_data_analyst.md", "sample_data/jobs.csv", "agent/redact.py", "README.md",
])
def test_project_paths_are_allowed(path):
    assert cpd.check_path(path) == []


def test_content_check_flags_real_contact_details_only():
    assert cpd.check_content("a.md", "Contact: someone" + "@gmail.com")
    assert cpd.check_content("a.md", "Call 415-555-" + "2671")
    assert cpd.check_content("a.md", "key = AIza" + "x" * 35)
    assert cpd.check_content("a.md", "jordan.lee@example.com, (212) 555-0123, years 2021-2024") == []
    assert cpd.check_content("a.md", "123+456@users.noreply.github.com") == []


def test_the_repo_itself_passes_the_check():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not tracked:
        pytest.skip("not a git checkout")
    for path in tracked:
        assert cpd.check_path(path) == [], path
        if (ROOT / path).is_file():
            assert cpd.check_content(path, (ROOT / path).read_text(errors="replace")) == [], path


def test_gitignore_covers_private_files():
    ignored = (ROOT / ".gitignore").read_text()
    for pattern in ("my_data/*", "!my_data/README.md", "*.pdf", "*.docx", "*.xlsx", ".env", "evals/results/*"):
        assert pattern in ignored
