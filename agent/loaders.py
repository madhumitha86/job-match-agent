"""Read a resume and job posts from the formats people actually keep them in.

Everything here reads from memory or from a local path. Nothing is written to disk, so
files uploaded in the app never leave the session.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

TITLE_COLS = ("title", "job_title", "job title", "position", "role")
COMPANY_COLS = ("company", "company_name", "company name", "employer", "organization")
LOCATION_COLS = ("location", "city", "place")
URL_COLS = ("url", "link", "job_url", "job url", "posting")
TEXT_COLS = ("description", "job_description", "job description", "text", "details", "jd", "posting_text")


@dataclass
class Job:
    job_id: str
    title: str
    company: str
    description: str
    location: str = ""
    url: str = ""
    extra: dict = field(default_factory=dict)  # any other columns, such as your own notes or status

    def summary(self) -> dict:
        return {"job_id": self.job_id, "title": self.title, "company": self.company, "location": self.location}

    def full_text(self) -> str:
        head = f"{self.title} at {self.company}" + (f" ({self.location})" if self.location else "")
        return f"{head}\n\n{self.description}"


# ---------- resume ----------
def read_resume(data: bytes | str | Path, filename: str = "") -> str:
    """Resume text from a PDF, Word (.docx), Markdown or plain-text file, or from pasted text."""
    if isinstance(data, Path) or (isinstance(data, str) and not filename and Path(data).suffix and Path(data).exists()):
        path = Path(data)
        return read_resume(path.read_bytes(), path.name)
    if isinstance(data, str):
        return data.strip()
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    if suffix == ".docx":
        import docx  # python-docx

        document = docx.Document(io.BytesIO(data))
        return "\n".join(p.text for p in document.paragraphs).strip()
    return data.decode("utf-8", errors="replace").strip()


# ---------- jobs ----------
def _pick(row: dict, names: tuple[str, ...]) -> tuple[str, str]:
    lowered = {k.strip().lower(): k for k in row if k}
    for name in names:
        if name in lowered:
            key = lowered[name]
            return key, str(row[key] or "").strip()
    return "", ""


def jobs_from_rows(rows: list[dict]) -> list[Job]:
    jobs = []
    for i, row in enumerate(rows, start=1):
        used = []
        out = {}
        for attr, names in (("title", TITLE_COLS), ("company", COMPANY_COLS), ("location", LOCATION_COLS),
                            ("url", URL_COLS), ("description", TEXT_COLS)):
            key, value = _pick(row, names)
            used.append(key)
            out[attr] = value
        if not out["description"]:
            continue  # nothing to match against
        extra = {k: v for k, v in row.items() if k and k not in used and v not in (None, "")}
        jobs.append(Job(job_id=f"J{i}", title=out["title"] or "Untitled role", company=out["company"] or "Unknown company",
                        description=out["description"], location=out["location"], url=out["url"], extra=extra))
    return jobs


def jobs_from_csv(data: bytes | str) -> list[Job]:
    text = data.decode("utf-8-sig", errors="replace") if isinstance(data, bytes) else data
    return jobs_from_rows(list(csv.DictReader(io.StringIO(text))))


def jobs_from_jsonl(data: bytes | str) -> list[Job]:
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    return jobs_from_rows([json.loads(line) for line in text.splitlines() if line.strip()])


def jobs_from_text(text: str) -> list[Job]:
    """Pasted job posts, separated by a line of three or more dashes. The first line is the title,
    optionally "Title at Company"."""
    jobs = []
    for i, block in enumerate(re.split(r"^\s*-{3,}\s*$", text, flags=re.MULTILINE), start=1):
        block = block.strip()
        if not block:
            continue
        first, _, rest = block.partition("\n")
        first = first.strip().lstrip("#").strip()
        title, _, company = first.partition(" at ")
        jobs.append(Job(job_id=f"J{len(jobs) + 1}", title=title.strip() or "Untitled role",
                        company=company.strip() or "Unknown company", description=rest.strip() or first))
    return jobs


def jobs_from_folder(folder: str | Path) -> list[Job]:
    """One job per .txt or .md file, in name order."""
    texts = [p.read_text(encoding="utf-8") for p in sorted(Path(folder).glob("*")) if p.suffix.lower() in (".txt", ".md")]
    return jobs_from_text("\n---\n".join(texts))


def load_jobs(source: bytes | str | Path, filename: str = "") -> list[Job]:
    """Jobs from a CSV, a JSONL file, a folder of text files, or pasted text."""
    if isinstance(source, (str, Path)) and not filename and Path(source).exists():
        path = Path(source)
        if path.is_dir():
            return jobs_from_folder(path)
        return load_jobs(path.read_bytes(), path.name)
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        return jobs_from_csv(source)
    if suffix in (".jsonl", ".json"):
        return jobs_from_jsonl(source)
    if suffix in (".xlsx", ".xls"):
        import pandas as pd

        df = pd.read_excel(io.BytesIO(source) if isinstance(source, bytes) else source).fillna("")
        return jobs_from_rows(df.astype(str).to_dict("records"))
    text = source.decode("utf-8", errors="replace") if isinstance(source, bytes) else str(source)
    return jobs_from_text(text)
