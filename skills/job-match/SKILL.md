---
name: job-match
description: Use when the user shares a resume and one or more job posts and wants fit scores, skill gaps, or tailored resume bullets.
---

# Job match

Compare a resume against job posts. Rank them by fit, explain matches and gaps, and draft tailored bullets that only use real experience.

## Inputs
- **Resume:** a PDF, Word file or pasted text. Read it fully.
- **Job posts:** pasted text, links, or a CSV or Excel tracker. If it's a tracker, find the title, company and description columns, and ask only if you can't tell.

## Privacy
- Don't repeat the user's phone, email or address in outputs.
- Never write their resume or job data into a repo, public file or shared page unless they ask.

## Steps
1. **Extract the resume profile:** skills (tools, languages, methods), years of experience, domains, notable achievements with metrics, education and certifications.
2. **Parse each job:** must-have skills, nice-to-have skills, seniority, domain and key responsibilities.
3. **Score fit from 0 to 100 for each job:**
   - Must-have skills matched: 50%
   - Nice-to-have skills matched: 15%
   - Seniority and years: 15%
   - Domain and responsibilities overlap: 20%
   Say how confident you are, and lower the score when the evidence is thin.
4. **Skills:** list matched skills, each with the resume line that proves it. List gaps, each with a short plan to close it, such as a course, a small project or a certification.
5. **Tailored bullets:** write 3 to 5 bullets for each job in the job's own language. Each bullet must cite the resume line it comes from. Never invent tools, employers, metrics or experience. If there's no evidence, say it's a gap.

## Output
Start with a ranked table: Rank, Job, Company, Fit, Top gap. Then give one section for each job, covering the score and why, matched skills, gaps and plan, and tailored bullets with their sources.

If the user asks, finish with the top 3 jobs to apply for first and one sentence on why for each.
