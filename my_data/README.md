# my_data/ (private)

Put your real files here: your resume (`.pdf`, `.docx`, `.md` or `.txt`) and your job posts
(`jobs.csv`, an Excel tracker, or a folder of `.txt` files).

Git ignores everything in this folder except this README, and the pre-commit check blocks it too,
so nothing you put here can end up on GitHub.

```bash
python match.py --resume my_data/resume.pdf --jobs my_data/jobs.csv --hide "Your Name" "Current Employer"
```
