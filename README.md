# 🎯 Job Match Agent: an AI agent that ranks job posts against your resume, honestly

Give it a resume and a list of job posts. The agent reads each post, compares the skills, judges the real fit (seniority, domain, related experience), explains the gaps and how to close them, and rewrites your resume bullets for each job, **using only experience that is really on your resume**.

> **Live demo:** _add your Streamlit link here_ (runs on fictional sample data, or upload your own)
> **Accuracy:** _XX% tier accuracy on 16 hand-labelled resume/job pairs, versus 75% for a keyword-only baseline (see [Evaluation](#evaluation))_

![Demo](docs/demo.gif) <!-- Record a 20-second GIF of the app and save it as docs/demo.gif -->

## Why I built this

Job hunting means reading dozens of posts and asking the same questions each time: *Am I a fit? What's missing? How should I word my experience for this one?* Keyword "match scores" on job sites miss the obvious (a bank risk role that requires a CFA scores 100% because it mentions SQL and Excel). And generic AI resume tools tend to invent experience you don't have.

This project explores two things: whether an agent can judge fit better than keyword matching, **measured on a labelled test set**, and how to stop an LLM from making things up, **enforced in code, not just in the prompt**.

## What it does

- **Ranks every job by fit** (0-100, strong / possible / stretch) with a short reason, next to a keyword-only score for comparison.
- **Explains the gaps** and gives a concrete plan for the top ones (a small project, a course, or how to talk about related experience).
- **Writes tailored resume bullets that can't be invented.** Each bullet must quote the resume line it comes from, and may not name a skill the resume doesn't show. Bullets that fail the check are sent back to the agent as an error, and it rewrites them. The app shows the quote under each bullet.
- **Finds new jobs and emails you the best ones.** Searches free job APIs, matches the results and sends a digest of only new matches (see [below](#find-new-jobs-and-email-yourself-a-digest)).
- **Follow-up questions.** "Which skill should I learn first?", "Write a cover letter opening for my top match."
- **Two model providers.** Gemini (free key, the default) or Claude: switch with one setting, `LLM_PROVIDER`. Gemini retries busy (503) and rate-limit (429) errors with backoff, then falls back to a lighter model.
- **Reads what you already have:** resume as PDF, Word, Markdown or text; jobs as a CSV or Excel tracker (column names are matched flexibly), JSONL, a folder of text files, or pasted text.
- **Private by design.** See below.

## Privacy

This repo contains **no real personal data**. Both resumes and all eight job posts in `sample_data/` are fictional, with `example.com` emails and 555-01xx phone numbers.

| Risk | What stops it |
|---|---|
| Your resume or job tracker gets committed | `my_data/` is git-ignored (only its README is tracked), and so are `.pdf`, `.docx`, `.xlsx` and similar files anywhere in the repo |
| A private file slips past `.gitignore` | `scripts/check_private_data.py` runs as a **pre-commit hook** and in **GitHub Actions** on every push. It blocks `my_data/`, documents, files named like a resume or CV, real email addresses, real phone numbers and API keys |
| Personal details are sent to the AI | `agent/redact.py` removes email, phone, links, street address and your name before anything leaves your machine, plus any words you list (a current employer, say). The app shows exactly what the model sees |
| Uploads are stored on the server | The app reads uploads in memory and never writes them to disk |
| Results leak through outputs | Eval results and reports go to git-ignored folders |

A note on providers: on Gemini's free tier, Google may use prompts to improve its products. The redaction above removes your contact details either way, but for a real job search you may prefer a paid key (Gemini or Claude).

## Architecture

```mermaid
flowchart LR
    R[Resume<br/>PDF / Word / text] --> X[Redact personal details]
    J[Job posts<br/>CSV / Excel / text] --> S[Match session]
    X --> S
    S --> L{Agent loop}
    L -->|tools| C[Gemini or Claude<br/>function calling]
    C --> T1[list_jobs]
    C --> T2[read_resume / read_job]
    C --> T3[compare_skills<br/>keyword baseline]
    C --> T4[submit_assessment]
    T4 --> G{Grounding check<br/>every bullet quotes the resume,<br/>no invented skills}
    G -->|fails: error back to agent| L
    G -->|passes| A[Ranked table, gaps,<br/>tailored bullets, report]
```

**How the loop works** (`agent/agent.py` for Claude, `agent/gemini_agent.py` for Gemini):

1. The agent lists the jobs and reads the redacted resume.
2. For each job it reads the post and calls `compare_skills`, a deterministic keyword comparison that splits required from "nice to have" skills.
3. It then makes its own judgement (raising the score for related experience such as Looker vs Tableau, lowering it for seniority or a required licence) and calls `submit_assessment`.
4. `submit_assessment` checks every tailored bullet against the resume. If a bullet invents a skill or misquotes the resume, the assessment is rejected with the reason, and the agent fixes it.
5. When every job is recorded, it answers with a ranked summary and the skills that would unlock the most jobs.

| File | What it does |
|---|---|
| `app.py` | Streamlit app: upload or use sample data, ranked results, follow-up chat, report download |
| `match.py` | Run a match from the terminal |
| `find_jobs.py` | Search live jobs, match them and email yourself a digest |
| `agent/agent.py` | The agent loop for Claude (Anthropic Messages API, tool use) |
| `agent/gemini_agent.py` | The same loop for Gemini (Google Gen AI SDK, function calling) |
| `agent/tools.py` | Tool definitions and their implementations |
| `agent/skills.py` | Skills dictionary (about 60 skills with aliases), required vs preferred split, keyword score |
| `agent/grounding.py` | Checks that tailored bullets only use what's on the resume |
| `agent/redact.py` | Removes personal details before anything is sent to the model |
| `agent/loaders.py` | Reads resumes and job posts in common formats |
| `agent/search.py` | Job search through the Remotive and Adzuna APIs, de-duplication, shortlist, jobs already sent |
| `agent/emailer.py` | Builds the digest (HTML and plain text) and sends it over SMTP |
| `scripts/check_private_data.py` | Pre-commit and CI check that blocks private data |
| `skills/job-match/SKILL.md` | The same method as a Claude skill you can install in Claude.ai or Claude Code |
| `evals/` | Labelled test set and scoring script |
| `tests/` | Offline unit tests (no API key needed) |

## Tech stack

Python · Gemini API (`gemini-3.8-flash`, function calling) · Claude API (`claude-opus-5-5`, tool use) · Streamlit · pandas · pypdf · python-docx · pytest · GitHub Actions · Remotive and Adzuna job APIs · SMTP

## Run it locally

You need Python 3.10 or newer and one API key: a free Gemini key from [Google AI Studio](https://aistudio.google.com/apikey), or an Anthropic key from [console.anthropic.com](https://console.anthropic.com) with `LLM_PROVIDER=anthropic`.

```bash
git clone https://github.com/madhumitha86/job-match-agent.git
cd job-match-agent
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
git config core.hooksPath .githooks   # turn on the private-data check for your commits
cp .env.example .env               # then paste your API key into .env
streamlit run app.py
```

From the terminal, with your own files in the private folder:

```bash
python match.py --sample           # fictional sample data
python match.py --resume my_data/resume.pdf --jobs my_data/jobs.csv --hide "Your Name" --save my_data/report.md
```

## Evaluation

`evals/labels.jsonl` holds 16 hand-labelled pairs (two fictional resumes, a data analyst and an ML engineer, against eight fictional job posts), each with a tier (strong / possible / stretch) and a one-line reason. Several are deliberately hard for keyword matching: a bank risk role that needs a CFA and 3 years of credit risk scores 100 on keywords for the analyst, but is a stretch.

The script runs the agent on each resume and reports **tier accuracy**, **within-one-tier accuracy** and **Spearman rank correlation** between the agent's score and the label, next to the same numbers for the keyword baseline. It also re-checks every recorded bullet and counts how often the grounding check sent a bullet back.

```bash
python -m evals.run_eval                     # full run (uses your API key)
python -m evals.run_eval --provider claude   # compare providers
python -m evals.run_eval --dry-run           # keyword baseline only, no API calls
```

| Method | Tier accuracy | Within one tier | Spearman |
|---|---|---|---|
| Keyword baseline | 75% (12/16) | 94% | 0.73 |
| Agent (_model_) | _x%_ | _x%_ | _x_ |

_Fill in the agent row with your own run, and write one or two sentences about where it disagreed with the labels and what you changed. Also report "bullets sent back to fix": it shows the grounding check at work._

## Find new jobs and email yourself a digest

`find_jobs.py` searches live job posts, runs the agent on the best ones and emails you the top matches. It runs when you start it, not on a schedule.

```bash
python find_jobs.py --resume my_data/resume.pdf --query "data analyst" "analytics engineer"
python find_jobs.py --resume my_data/resume.pdf --query "data analyst" --where Bangalore --country in
python find_jobs.py --sample --query "data analyst" --no-email     # try it first: saves the digest to my_data/
```

1. **Search.** It uses official, free job APIs, with no scraping: [Remotive](https://github.com/remotive-com/remote-jobs-api) for remote jobs (no key needed) and, if you add a free key from [Adzuna](https://developer.adzuna.com/), jobs by country and city. Duplicates are removed. Every job in the email links back to its source.
2. **Shortlist.** Jobs are pre-ranked by keyword match, and only the top 8 (`--top`) go to the agent, which keeps the free Gemini quota low.
3. **Match.** The agent scores each one exactly as in the app, including the grounding check on bullets.
4. **Email.** Jobs scoring 50 or more (`--min-score`) are emailed with the score, the reason, the gaps and three tailored bullets. Jobs you've already been sent are remembered in `my_data/seen_jobs.json`, so the next email only has new ones.

**Email setup (Gmail):** turn on 2-Step Verification, create an [app password](https://myaccount.google.com/apppasswords), and put it in `.env`. Never use your normal password, and never commit `.env`:

```
SMTP_USER=you@example.com
SMTP_PASSWORD=your-16-character-app-password
EMAIL_TO=you@example.com
```

**Or run it from GitHub:** the **Find jobs and email me** workflow on the Actions tab runs only when you click **Run workflow**. It reads your settings from repository secrets (listed at the top of `.github/workflows/find-jobs.yml`). Your resume goes in the `RESUME_B64` secret as base64 (`base64 -i my_data/resume.pdf` on a Mac, `base64 -w0 my_data/resume.pdf` on Linux), never as a file in the repo. The script prints only counts, so nothing personal appears in the public log.

Remotive's terms ask for no more than about four searches a day, and its listings are 24 hours old. Adzuna's descriptions are short snippets, so its scores are rougher.

## Use it as a Claude skill

The same matching method is also packaged as a [Claude skill](https://support.claude.com/en/articles/12512180-use-skills-in-claude) in [`skills/job-match/SKILL.md`](skills/job-match/SKILL.md), so anyone can use it in a Claude chat without running the app: share a resume and some job posts and ask Claude to match them. It scores fit with fixed weights (must-have skills 50%, nice-to-have 15%, seniority 15%, domain 20%), cites the resume line behind every matched skill and tailored bullet, and never invents experience.

**Claude.ai** (Free, Pro, Max, Team and Enterprise plans):

1. Turn on code execution: Settings > Capabilities > "Code execution and file creation".
2. Download the `skills/job-match` folder and zip it, keeping the folder name `job-match` (the zip must contain `job-match/SKILL.md`).
3. Go to **Plugins** in the sidebar (claude.ai/plugins), click **Add**, then **Upload plugin**, and choose the zip. If your sidebar shows **Customize** instead, go to Customize > Skills, click **+**, then **Create skill** > **Upload a skill**.

**Claude Code:**

```bash
mkdir -p ~/.claude/skills
cp -r skills/job-match ~/.claude/skills/      # for all your projects
# or, for one project only: cp -r skills/job-match .claude/skills/
```

Then type `/job-match`, or just ask Claude to compare your resume with some job posts and it loads the skill itself.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use fake Claude and Gemini clients, so they run without an API key: redaction, the private-data check (including a check that the repo itself passes), skill matching, the grounding check, loaders, each tool, both agent loops, Gemini retries and fallback, job search parsing and de-duplication, the email digest, and the eval maths. GitHub Actions runs them, and the privacy check, on every push.

## What I'd do next

- Grow the labelled set with more resumes and roles, and have a second person label it to measure agreement.
- Replace the hand-made skills dictionary with an embedding-based matcher, and measure whether it beats the keyword baseline on its own.
- Read job posts straight from a URL.
- Let the agent choose the search terms itself from the resume.
- Track applications and outcomes over time to learn which fit scores actually lead to interviews.

## License

MIT. All sample data is fictional.
