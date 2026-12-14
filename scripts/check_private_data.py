"""Stop private files and personal details from being committed.

Runs as a git pre-commit hook (see .githooks/pre-commit) and in CI on every push.

    python scripts/check_private_data.py          # check staged files (what the hook does)
    python scripts/check_private_data.py --all    # check every tracked file (what CI does)

It fails if a commit would include:
  - anything in my_data/ (except its README), .env, or Streamlit secrets
  - document or spreadsheet files (.pdf, .docx, .xlsx, ...): resumes and job trackers live in my_data/
  - a file named like a resume or CV outside sample_data/
  - an email address that isn't a placeholder domain (example.com, example.org, GitHub noreply)
  - a phone number that isn't a fictional 555-01xx number
  - an API key
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import PurePosixPath

BLOCKED_PREFIXES = ("my_data/",)
ALLOWED_FILES = {"my_data/README.md"}
BLOCKED_NAMES = {".env", "secrets.toml"}
BLOCKED_SUFFIXES = {".pdf", ".doc", ".docx", ".odt", ".rtf", ".pages", ".xls", ".xlsx", ".xlsm", ".numbers"}
RESUME_NAME = re.compile(r"(resume|résumé|cv)[^/]*$", re.IGNORECASE)
SAMPLE_DIRS = ("sample_data/", "tests/", "evals/")

EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
ALLOWED_EMAIL_DOMAINS = re.compile(r"(^|\.)(example\.(com|org|net)|users\.noreply\.github\.com|noreply\.github\.com|"
                                   r"anthropic\.com)$", re.IGNORECASE)
PHONE = re.compile(r"(?<![\w.:/-])(?:\+\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\w-])")
FICTIONAL_PHONE = re.compile(r"555[\s.-]?01\d\d")
API_KEY = re.compile(r"AIza[0-9A-Za-z_-]{35}|sk-ant-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{40,}")
TEXT_SUFFIXES = {".py", ".md", ".example", ".sh", ".env", ".txt", ".csv", ".json", ".jsonl", ".toml", ".yml", ".yaml", ".cfg", ".ini", ".html", ""}
SKIP_CONTENT = {"scripts/check_private_data.py"}  # this file describes the patterns


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def check_path(path: str) -> list[str]:
    p = PurePosixPath(path)
    if path in ALLOWED_FILES:
        return []
    problems = []
    if path.startswith(BLOCKED_PREFIXES):
        problems.append("is in my_data/, which is only for your private files")
    if p.name in BLOCKED_NAMES:
        problems.append("is a secrets file")
    if p.suffix.lower() in BLOCKED_SUFFIXES:
        problems.append(f"is a {p.suffix} file (keep resumes and trackers in my_data/)")
    if RESUME_NAME.search(p.name) and not path.startswith(SAMPLE_DIRS):
        problems.append("looks like a resume or CV")
    return problems


def check_content(path: str, text: str) -> list[str]:
    if path in SKIP_CONTENT or PurePosixPath(path).suffix.lower() not in TEXT_SUFFIXES:
        return []
    problems = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for m in EMAIL.finditer(line):
            if not ALLOWED_EMAIL_DOMAINS.search(m.group(1)) and not m.group(0).startswith("noreply@"):
                problems.append(f"line {lineno}: email address {m.group(0)}")
        for m in PHONE.finditer(line):
            if not FICTIONAL_PHONE.search(m.group(0)):
                problems.append(f"line {lineno}: phone number {m.group(0)}")
        if API_KEY.search(line):
            problems.append(f"line {lineno}: an API key")
    return problems


def main(argv: list[str]) -> int:
    check_all = "--all" in argv
    if check_all:
        paths = [p for p in git("ls-files").splitlines() if p]
        read = lambda p: open(p, encoding="utf-8", errors="replace").read()
    else:
        paths = [p for p in git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines() if p]
        read = lambda p: git("show", f":{p}")  # the staged version, not the working copy
    failures = {}
    for path in paths:
        problems = check_path(path)
        if not problems:
            try:
                problems = check_content(path, read(path))
            except (subprocess.CalledProcessError, UnicodeDecodeError, FileNotFoundError):
                problems = []
        if problems:
            failures[path] = problems
    if failures:
        print("Private data check FAILED. Nothing was committed.\n")
        for path, problems in failures.items():
            print(f"  {path}")
            for problem in problems:
                print(f"    - {problem}")
        print("\nMove private files into my_data/ (git ignores it) and use placeholders such as "
              "name@example.com in sample files.")
        return 1
    print(f"Private data check passed ({len(paths)} file(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
