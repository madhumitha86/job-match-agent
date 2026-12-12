"""Score the agent against hand-labelled fit tiers, and compare it with a keyword-only baseline.

Two fictional resumes x eight fictional job posts = 16 labelled pairs (evals/labels.jsonl).

    python -m evals.run_eval                   # full run (uses your API key)
    python -m evals.run_eval --provider claude
    python -m evals.run_eval --dry-run         # keyword baseline only, no API calls
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

from agent import MatchSession, create_agent, load_jobs, model_name, read_resume, redact
from agent.grounding import check_bullet
from agent.skills import compare, tier_for

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample_data"
TIERS = {"stretch": 0, "possible": 1, "strong": 2}
TASK = "Match and rank all the jobs against my resume."


def load_labels(path: Path = ROOT / "evals" / "labels.jsonl") -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def spearman(xs: list[float], ys: list[float]) -> float:
    """Spearman rank correlation with average ranks for ties (no scipy needed)."""
    def ranks(values):
        order = sorted(range(len(values)), key=lambda i: values[i])
        out = [0.0] * len(values)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2
            i = j + 1
        return out

    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    var = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return cov / var if var else 0.0


def score(rows: list[dict], key: str) -> dict:
    """Accuracy, within-one-tier accuracy and Spearman for predictions in rows[i][key] (a 0-100 score)."""
    rows = [r for r in rows if r.get(key) is not None]
    if not rows:
        return {"n": 0}
    exact = sum(tier_for(r[key]) == r["tier"] for r in rows)
    near = sum(abs(TIERS[tier_for(r[key])] - TIERS[r["tier"]]) <= 1 for r in rows)
    return {
        "n": len(rows),
        "tier_accuracy": round(exact / len(rows), 3),
        "within_one_tier": round(near / len(rows), 3),
        "spearman": round(spearman([r[key] for r in rows], [TIERS[r["tier"]] for r in rows]), 3),
    }


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["gemini", "anthropic", "claude"])
    parser.add_argument("--dry-run", action="store_true", help="keyword baseline only, no API calls")
    args = parser.parse_args()
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider

    jobs = load_jobs(SAMPLE / "jobs.csv")
    by_resume = defaultdict(list)
    for label in load_labels():
        by_resume[label["resume"]].append(dict(label))

    report = {"model": None if args.dry_run else model_name(), "resumes": {}}
    all_rows, bullets, ungrounded, rejected = [], 0, 0, 0
    for resume_file, rows in by_resume.items():
        resume = redact(read_resume(SAMPLE / resume_file))
        job_text = {j.job_id: j.full_text() for j in jobs}
        for r in rows:
            r["keyword_score"] = compare(resume, job_text[r["job_id"]]).keyword_score
        if not args.dry_run:
            session = MatchSession(resume, jobs)
            agent = create_agent(session)
            start = time.time()
            result = agent.ask(TASK)
            got = {a.job_id: a for a in result.assessments}
            rejected += result.rejected_bullets
            for r in rows:
                a = got.get(r["job_id"])
                r["agent_score"] = a.fit_score if a else None
            for a in result.assessments:  # independent re-check of every recorded bullet
                for b in a.tailored_bullets:
                    bullets += 1
                    ungrounded += bool(check_bullet(b["bullet"], b["resume_evidence"], resume))
            report["resumes"][resume_file] = {"seconds": round(time.time() - start, 1), "turns": result.turns,
                                              "input_tokens": result.input_tokens, "output_tokens": result.output_tokens}
            print(f"{resume_file}: {len(got)}/{len(rows)} jobs assessed in {time.time() - start:.0f}s")
        all_rows += rows

    report["keyword_baseline"] = score(all_rows, "keyword_score")
    if not args.dry_run:
        report["agent"] = score(all_rows, "agent_score")
        report["bullets"] = {"recorded": bullets, "ungrounded_after_recheck": ungrounded,
                             "submissions_sent_back_to_fix": rejected}
    report["rows"] = all_rows

    print(f"\n{'job':<5}{'resume':<26}{'label':<10}{'keyword':>8}{'agent':>7}")
    for r in all_rows:
        agent_score = r.get("agent_score")
        print(f"{r['job_id']:<5}{r['resume']:<26}{r['tier']:<10}{r['keyword_score']:>8}"
              f"{'' if agent_score is None else agent_score:>7}")
    print("\nKeyword baseline:", report["keyword_baseline"])
    if not args.dry_run:
        print("Agent:           ", report["agent"])
        print("Bullets:         ", report["bullets"])
    out = ROOT / "evals" / "results" / f"eval_{'baseline' if args.dry_run else 'agent'}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(report, indent=2))
    print(f"\nSaved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
