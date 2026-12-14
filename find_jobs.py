"""Search live job posts, match them against your resume, and email yourself the best new ones.

    python find_jobs.py --resume my_data/resume.pdf --query "data analyst" "analytics engineer"
    python find_jobs.py --resume my_data/resume.pdf --query "data analyst" --where Bangalore --country in
    python find_jobs.py --sample --query "data analyst" --no-email      # try it without your own data

Settings can also come from .env: JOB_QUERIES (comma-separated), JOB_WHERE, JOB_COUNTRY, RESUME_PATH,
plus the SMTP_* settings in agent/emailer.py. Jobs you've already been sent are remembered in
my_data/seen_jobs.json (git-ignored), so each email only has new ones.

This prints counts only, never resume text or job details, so it is safe to run in a public CI log.
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent import MatchSession, create_agent, read_resume, redact
from agent.emailer import digest_html, digest_subject, digest_text, send_email
from agent.providers import friendly_error
from agent.search import SeenJobs, search_jobs, shortlist

ROOT = Path(__file__).resolve().parent
MY_DATA = ROOT / "my_data"
TASK = ("Match and rank all the jobs against my resume. These came from a live job search, so some may be "
        "irrelevant: score those low and keep their bullets short.")


def load_resume_text(args) -> str:
    if args.sample:
        return read_resume(ROOT / "sample_data" / "resume_data_analyst.md")
    if os.getenv("RESUME_B64"):  # for a GitHub Actions secret: the resume file, base64-encoded
        name = os.getenv("RESUME_FILENAME", "resume.pdf")
        return read_resume(base64.b64decode(os.environ["RESUME_B64"]), name)
    path = args.resume or os.getenv("RESUME_PATH")
    if not path:
        sys.exit("Give --resume my_data/your_resume.pdf (or set RESUME_PATH in .env), or use --sample.")
    return read_resume(Path(path))


def main() -> int:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--resume")
    p.add_argument("--sample", action="store_true", help="use the fictional sample resume")
    p.add_argument("--query", nargs="*", default=[s.strip() for s in os.getenv("JOB_QUERIES", "").split(",") if s.strip()],
                   help='what to search for, e.g. "data analyst" "BI analyst"')
    p.add_argument("--where", default=os.getenv("JOB_WHERE", ""), help="city or region (Adzuna only)")
    p.add_argument("--country", default=os.getenv("JOB_COUNTRY", "in"), help="Adzuna country code, e.g. in, us, gb")
    p.add_argument("--top", type=int, default=int(os.getenv("JOB_TOP", "8")), help="how many jobs the agent assesses")
    p.add_argument("--min-score", type=int, default=int(os.getenv("JOB_MIN_SCORE", "50")),
                   help="only email jobs scoring at least this")
    p.add_argument("--hide", nargs="*", default=[], help="extra words to hide from the model, e.g. your name")
    p.add_argument("--no-email", action="store_true", help="save the digest to my_data/ instead of emailing it")
    p.add_argument("--include-seen", action="store_true", help="don't skip jobs you were already sent")
    args = p.parse_args()
    if not args.query:
        p.error('give at least one --query, e.g. --query "data analyst", or set JOB_QUERIES in .env')

    resume = redact(load_resume_text(args), extra_terms=args.hide)
    seen = SeenJobs(MY_DATA / "seen_jobs.json")

    errors = []
    found = search_jobs(args.query, where=args.where, country=args.country,
                        on_error=lambda source, exc: errors.append(source))
    fresh = found if args.include_seen else seen.new_only(found)
    print(f"Found {len(found)} job(s), {len(fresh)} new." + (f" Sources that failed: {', '.join(errors)}." if errors else ""))
    if not fresh:
        print("Nothing new to send.")
        return 0

    jobs = shortlist(fresh, resume, args.top)
    print(f"The agent is assessing the top {len(jobs)} by keyword match...")
    try:
        result = create_agent(MatchSession(resume, jobs)).ask(TASK)
    except Exception as exc:
        print(friendly_error(exc))
        return 1
    good = [a for a in result.assessments if a.fit_score >= args.min_score]
    print(f"Assessed {len(result.assessments)}; {len(good)} scored {args.min_score} or more.")

    sources = {j.job_id: j.extra.get("source", "") for j in jobs}
    subject = digest_subject(good or result.assessments)
    summary = result.answer if good else f"No new job scored {args.min_score}+ today. Here are the closest ones."
    picks = good or result.assessments[:3]
    text, body = digest_text(picks, summary, sources), digest_html(picks, summary, sources)

    if args.no_email:
        out = MY_DATA / "job_digest.html"
        out.parent.mkdir(exist_ok=True)
        out.write_text(body, encoding="utf-8")
        print(f"Saved the digest to {out.relative_to(ROOT)} (git-ignored).")
    else:
        try:
            send_email(subject, text, body)
        except Exception as exc:
            print(f"Couldn't send the email: {type(exc).__name__}. Check SMTP_USER, SMTP_PASSWORD and EMAIL_TO.")
            return 1
        print("Digest emailed.")
    seen.add(jobs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
