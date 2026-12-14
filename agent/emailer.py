"""Build the job digest and send it by email over SMTP.

Settings come from environment variables (or GitHub/Streamlit secrets), never from the repo:
  SMTP_USER       the address that sends (e.g. your Gmail address)
  SMTP_PASSWORD   for Gmail, an app password (Google Account > Security > App passwords), not your real password
  EMAIL_TO        who gets the digest (defaults to SMTP_USER)
  SMTP_HOST       default smtp.gmail.com
  SMTP_PORT       default 465 (SSL)
"""

from __future__ import annotations

import html
import os
import smtplib
import ssl
from datetime import date
from email.message import EmailMessage

from .tools import Assessment

TIER_COLOR = {"strong": "#1f8a70", "possible": "#c98a00", "stretch": "#b3443a"}


def digest_subject(assessments: list[Assessment], today: date | None = None) -> str:
    today = today or date.today()
    strong = sum(a.tier == "strong" for a in assessments)
    return f"Job matches {today:%d %b}: {len(assessments)} new, {strong} strong"


def digest_text(assessments: list[Assessment], summary: str = "", sources: dict[str, str] | None = None) -> str:
    sources = sources or {}
    lines = [summary.strip(), ""] if summary.strip() else []
    for i, a in enumerate(assessments, start=1):
        lines += [f"{i}. {a.fit_score}/100 ({a.tier}) {a.title} at {a.company}", f"   {a.summary}"]
        if a.missing_skills:
            lines.append(f"   Gaps: {', '.join(a.missing_skills[:4])}")
        if a.url:
            lines.append(f"   {a.url}" + (f" (via {sources[a.job_id]})" if a.job_id in sources else ""))
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def digest_html(assessments: list[Assessment], summary: str = "", sources: dict[str, str] | None = None) -> str:
    sources = sources or {}
    e = html.escape
    rows = []
    for a in assessments:
        color = TIER_COLOR.get(a.tier, "#555")
        link = f'<a href="{e(a.url)}">{e(a.title)}</a>' if a.url else e(a.title)
        via = f' <span style="color:#888">via {e(sources[a.job_id])}</span>' if a.job_id in sources else ""
        bullets = "".join(f"<li>{e(b['bullet'])}</li>" for b in a.tailored_bullets[:3])
        rows.append(f"""
<div style="border:1px solid #e3e3e3;border-radius:8px;padding:12px 16px;margin:12px 0">
  <div style="font-size:16px"><b style="color:{color}">{a.fit_score}/100 {e(a.tier)}</b> &nbsp; {link} at {e(a.company)}{via}</div>
  <p style="margin:8px 0">{e(a.summary)}</p>
  <p style="margin:4px 0"><b>Matches:</b> {e(', '.join(a.matched_skills[:6]))}</p>
  <p style="margin:4px 0"><b>Gaps:</b> {e(', '.join(a.missing_skills[:4]) or 'none')}</p>
  {f'<p style="margin:8px 0 2px"><b>Bullets for this job:</b></p><ul style="margin:0">{bullets}</ul>' if bullets else ''}
</div>""")
    intro = f"<p>{e(summary).replace(chr(10), '<br>')}</p>" if summary.strip() else ""
    return (f'<div style="font-family:Arial,sans-serif;max-width:680px">{intro}{"".join(rows)}'
            f'<p style="color:#888;font-size:12px">Sent by your job match agent. Scores are a guide, not a verdict.</p></div>')


def email_settings() -> dict:
    user = os.getenv("SMTP_USER", "")
    return {
        "host": os.getenv("SMTP_HOST", "smtp.gmail.com"),
        "port": int(os.getenv("SMTP_PORT", "465")),
        "user": user,
        "password": os.getenv("SMTP_PASSWORD", ""),
        "to": os.getenv("EMAIL_TO", user),
    }


def send_email(subject: str, text: str, html_body: str, settings: dict | None = None, smtp_factory=None) -> None:
    s = settings or email_settings()
    if not (s["user"] and s["password"] and s["to"]):
        raise RuntimeError("Email isn't set up: set SMTP_USER, SMTP_PASSWORD and EMAIL_TO (see README).")
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, s["user"], s["to"]
    msg.set_content(text)
    msg.add_alternative(html_body, subtype="html")
    factory = smtp_factory or (lambda: smtplib.SMTP_SSL(s["host"], s["port"], context=ssl.create_default_context()))
    with factory() as server:
        server.login(s["user"], s["password"])
        server.send_message(msg)
