"""Match a resume against job posts from the terminal.

    python match.py --sample
    python match.py --resume my_data/resume.pdf --jobs my_data/jobs.csv --hide "Your Name"
    python match.py --resume my_data/resume.pdf --jobs my_data/jobs.csv --save my_data/report.md
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from agent import MatchSession, create_agent, load_jobs, read_resume, redact
from agent.report import to_markdown

SAMPLE = Path(__file__).resolve().parent / "sample_data"


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resume", help="resume file: .pdf, .docx, .md or .txt")
    parser.add_argument("--jobs", help="jobs: .csv, .xlsx, .jsonl, a .txt file, or a folder of .txt/.md files")
    parser.add_argument("--sample", action="store_true", help="use the fictional sample resume and jobs")
    parser.add_argument("--hide", nargs="*", default=[], help="extra words to hide from the model, e.g. your name")
    parser.add_argument("--provider", choices=["gemini", "anthropic", "claude"])
    parser.add_argument("--save", help="write a Markdown report here (keep it in my_data/, which git ignores)")
    parser.add_argument("--task", default="Match and rank all the jobs against my resume.")
    args = parser.parse_args()
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider

    resume_path = SAMPLE / "resume_data_analyst.md" if args.sample else args.resume
    jobs_path = SAMPLE / "jobs.csv" if args.sample else args.jobs
    if not resume_path or not jobs_path:
        parser.error("give --resume and --jobs, or --sample")

    resume = redact(read_resume(Path(resume_path)), extra_terms=args.hide)
    jobs = load_jobs(Path(jobs_path))
    print(f"Loaded {len(jobs)} job(s). Personal details removed from the resume before sending.\n")

    agent = create_agent(MatchSession(resume, jobs))

    def on_step(kind: str, data: dict) -> None:
        if kind == "tool_call":
            target = data["input"].get("job_id", "")
            print(f"  -> {data['name']} {target}")
        elif kind == "tool_result" and data["is_error"]:
            print(f"     ! {data['output'].splitlines()[0]}")
        elif kind == "retry":
            print(f"  (model busy, retrying in {data['delay']:.0f}s)")

    result = agent.ask(args.task, on_step=on_step)
    print("\n" + result.answer + "\n")
    for a in result.assessments:
        print(f"{a.fit_score:>3}  {a.tier:<9} {a.job_id:<4} {a.title} at {a.company}")
    if args.save:
        Path(args.save).write_text(to_markdown(result), encoding="utf-8")
        print(f"\nSaved {args.save}")


if __name__ == "__main__":
    main()
