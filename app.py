"""Streamlit app: match your resume against job posts.

Run locally:  streamlit run app.py

Privacy: uploaded files are read in memory and never written to disk. Contact details and any
words you list are removed from the resume before it is sent to the model.
"""

from __future__ import annotations

import hashlib
import os
import time

import streamlit as st
from dotenv import load_dotenv

from agent import MatchSession, create_agent, get_provider, has_api_key, load_jobs, model_name, read_resume, redact
from agent.providers import API_KEY_VARS, friendly_error
from agent.report import to_dataframe, to_markdown

load_dotenv()
# On Streamlit Cloud, settings come from the app's Secrets instead of a .env file.
for key in ("LLM_PROVIDER", "ANTHROPIC_API_KEY", "CLAUDE_MODEL", "CLAUDE_EFFORT", "GEMINI_API_KEY", "GEMINI_MODEL",
            "GEMINI_EFFORT", "GEMINI_FALLBACK_MODEL"):
    try:
        if key in st.secrets and not os.getenv(key):
            os.environ[key] = str(st.secrets[key])
    except FileNotFoundError:
        break

SAMPLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_data")
SAMPLE_RESUMES = {"Data analyst (fictional)": "resume_data_analyst.md",
                  "ML engineer (fictional)": "resume_ml_engineer.md"}
TIER_ICON = {"strong": "🟢", "possible": "🟡", "stretch": "🔴"}
FOLLOW_UPS = [
    "Which one skill should I learn first to unlock the most of these jobs?",
    "Write a 3-sentence cover letter opening for my top match.",
    "What should I say in an interview about my biggest gap for the top job?",
]

st.set_page_config(page_title="Job match agent", page_icon="🎯", layout="wide")

# ---------- inputs ----------
with st.sidebar:
    st.header("🎯 Job match agent")
    st.write("Ranks job posts against a resume, explains the skill gaps, and rewrites your resume "
             "bullets for each job using only experience you really have.")
    use_sample = st.toggle("Use the fictional sample data", value=True)

    if use_sample:
        choice = st.selectbox("Sample resume", list(SAMPLE_RESUMES))
        resume_raw = read_resume(open(os.path.join(SAMPLE_DIR, SAMPLE_RESUMES[choice]), encoding="utf-8").read())
        with open(os.path.join(SAMPLE_DIR, "jobs.csv"), "rb") as f:
            jobs = load_jobs(f.read(), "jobs.csv")
        hide_terms = []
    else:
        resume_file = st.file_uploader("Your resume", type=["pdf", "docx", "md", "txt"])
        resume_paste = st.text_area("...or paste it", height=120)
        jobs_file = st.file_uploader("Job posts", type=["csv", "xlsx", "jsonl", "txt", "md"],
                                     help="A CSV or Excel file needs a description column; title, company, "
                                          "location and url are used if present.")
        jobs_paste = st.text_area("...or paste job posts, separated by a line of ---", height=120)
        hide_terms = [t.strip() for t in st.text_input(
            "Other words to hide from the AI", placeholder="your name, current employer").split(",") if t.strip()]
        resume_raw = (read_resume(resume_file.getvalue(), resume_file.name) if resume_file else resume_paste.strip())
        jobs = (load_jobs(jobs_file.getvalue(), jobs_file.name) if jobs_file
                else load_jobs(jobs_paste, "pasted.txt") if jobs_paste.strip() else [])
        st.caption("🔒 Files are read in memory and never saved. Your email, phone, links, address and name "
                   "are removed before anything is sent to the model.")

    resume = redact(resume_raw, extra_terms=hide_terms) if resume_raw else ""
    if resume:
        with st.expander("What the AI sees (redacted resume)"):
            st.text(resume)
    st.caption(f"Model: `{model_name()}` ({get_provider()})")

if not has_api_key():
    st.warning(f"Add your {API_KEY_VARS[get_provider()]} to a .env file (or to Streamlit secrets) to start.")
    st.stop()

if not resume or not jobs:
    st.title("Match your resume to job posts")
    st.info("Add a resume and at least one job post in the sidebar, or switch on the sample data.")
    st.stop()

# A new agent whenever the inputs change.
fingerprint = hashlib.sha256((resume + "".join(j.full_text() for j in jobs)).encode()).hexdigest()
if st.session_state.get("fingerprint") != fingerprint:
    st.session_state.fingerprint = fingerprint
    st.session_state.agent = create_agent(MatchSession(resume, jobs))
    st.session_state.result = None
    st.session_state.chat = []
agent = st.session_state.agent


def run(task: str):
    status = st.status("Working...", expanded=False)

    def on_step(kind: str, data: dict) -> None:
        job_id = data.get("input", {}).get("job_id", "") if kind == "tool_call" else ""
        labels = {"list_jobs": "Listing the jobs", "read_resume": "Reading the resume",
                  "read_job": f"Reading job {job_id}", "compare_skills": f"Comparing skills for {job_id}",
                  "submit_assessment": f"Scoring {job_id}"}
        if kind == "tool_call":
            status.update(label=labels.get(data["name"], data["name"]))
        elif kind == "tool_result" and data["is_error"]:
            status.write(f"⚠️ {data['output'].splitlines()[0]} (fixing it)")
        elif kind == "retry":
            status.update(label=f"The model is busy, retrying in {data['delay']:.0f}s")
        elif kind == "fallback":
            status.write(f"ℹ️ {data['from']} was busy, so this uses {data['to']}.")

    start = time.time()
    try:
        result = agent.ask(task, on_step=on_step)
    except Exception as exc:
        status.update(label="Something went wrong", state="error")
        st.error(friendly_error(exc))
        with st.expander("Technical details"):
            st.code(f"{type(exc).__name__}: {exc}")
        st.stop()
    status.update(label=f"Done in {time.time() - start:.0f}s", state="complete")
    return result


# ---------- main ----------
st.title("Match your resume to job posts")
st.write(f"{len(jobs)} job post(s) loaded.")

if st.session_state.result is None:
    if st.button("Match and rank my jobs", type="primary"):
        st.session_state.result = run("Match and rank all the jobs against my resume.")
        st.rerun()
    st.stop()

result = st.session_state.result
st.markdown(result.answer.replace("$", "\\$"))

assessments = agent.assessments and sorted(agent.assessments.values(), key=lambda a: -a.fit_score)
if assessments:
    st.dataframe(
        to_dataframe(assessments), hide_index=True, width="stretch",
        column_config={
            "Fit": st.column_config.ProgressColumn("Fit", min_value=0, max_value=100, format="%d"),
            "Keyword score": st.column_config.NumberColumn(help="Keyword-only baseline, for comparison"),
            "Link": st.column_config.LinkColumn(),
        },
    )
    for a in assessments:
        with st.expander(f"{TIER_ICON.get(a.tier, '')} {a.fit_score}/100: {a.title} at {a.company}"):
            st.write(a.summary)
            left, right = st.columns(2)
            left.markdown("**Matches**\n\n" + "\n".join(f"- {s}" for s in a.matched_skills))
            right.markdown("**Gaps**\n\n" + "\n".join(f"- {s}" for s in a.missing_skills))
            if a.gap_plan:
                st.markdown("**How to close the gaps**\n\n" + "\n".join(f"- **{g['skill']}:** {g['suggestion']}"
                                                                       for g in a.gap_plan))
            st.markdown("**Resume bullets for this job**")
            for b in a.tailored_bullets:
                st.markdown(f"- {b['bullet']}")
                st.caption(f"Based on: “{b['resume_evidence']}”")
    st.download_button("Download report (.md)", to_markdown(result), file_name="job_match_report.md")

with st.expander(f"How I got this ({len(result.steps)} steps, {result.turns} model turns, {result.model})"):
    for step in result.steps:
        st.caption(("⚠️ " if step["is_error"] else "") + f"{step['tool']} {step['input'].get('job_id', '')}")

# ---------- follow-up chat ----------
st.divider()
for q, a in st.session_state.chat:
    st.chat_message("user").markdown(q)
    st.chat_message("assistant").markdown(a.replace("$", "\\$"))
if not st.session_state.chat:
    cols = st.columns(len(FOLLOW_UPS))
    for col, example in zip(cols, FOLLOW_UPS):
        if col.button(example, width="stretch"):
            st.session_state.pending = example
            st.rerun()
question = st.chat_input("Ask a follow-up, e.g. how do I close the dbt gap?") or st.session_state.pop("pending", None)
if question:
    st.chat_message("user").markdown(question)
    with st.chat_message("assistant"):
        answer = run(question).answer
        st.markdown(answer.replace("$", "\\$"))
    st.session_state.chat.append((question, answer))
