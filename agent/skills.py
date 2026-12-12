"""A small skills dictionary and the keyword matching the agent uses as a first, checkable signal.

The LLM makes the final judgement, but it starts from this deterministic comparison, and the
same dictionary is used to check that drafted resume bullets don't claim skills the resume
doesn't show (see grounding.py). It also gives a keyword-only baseline for the eval.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# canonical name -> aliases (matched as whole words, case-insensitive)
SKILLS: dict[str, list[str]] = {
    # languages and query
    "SQL": ["sql", "t-sql", "postgresql", "postgres", "mysql", "sqlite"],
    "Python": ["python"],
    "R": ["r programming", "rstudio", "tidyverse", "ggplot2"],
    "JavaScript": ["javascript", "typescript", "node.js"],
    "Java": ["java"],
    "Scala": ["scala"],
    # spreadsheets and BI
    "Excel": ["excel", "vlookup", "xlookup", "pivot tables", "pivot table"],
    "Google Sheets": ["google sheets", "sheets"],
    "Apps Script": ["apps script"],
    "Tableau": ["tableau"],
    "Power BI": ["power bi", "powerbi", "dax"],
    "Looker": ["looker", "lookml"],
    "Looker Studio": ["looker studio", "data studio"],
    "Dashboards": ["dashboard", "dashboards", "dashboarding"],
    "Data visualization": ["data visualization", "data visualisation", "visualization", "data storytelling"],
    # data platforms and engineering
    "BigQuery": ["bigquery", "big query"],
    "Snowflake": ["snowflake"],
    "Redshift": ["redshift"],
    "dbt": ["dbt"],
    "Airflow": ["airflow", "cloud composer"],
    "Spark": ["spark", "pyspark", "databricks"],
    "ETL": ["etl", "elt", "data pipeline", "data pipelines"],
    "Data modeling": ["data modeling", "data modelling", "dimensional modeling", "star schema"],
    "Data quality": ["data quality", "data validation", "data cleaning", "data cleansing"],
    "Data governance": ["data governance", "data privacy", "gdpr"],
    # cloud and engineering practice
    "GCP": ["gcp", "google cloud", "vertex ai"],
    "AWS": ["aws", "amazon web services", "sagemaker", "s3"],
    "Azure": ["azure"],
    "Docker": ["docker", "containerization", "containerized"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Git": ["git", "github", "gitlab", "version control"],
    "CI/CD": ["ci/cd", "github actions", "continuous integration"],
    "REST APIs": ["rest api", "rest apis", "apis", "api"],
    "FastAPI": ["fastapi", "flask"],
    # analysis and statistics
    "pandas": ["pandas", "numpy", "dataframes"],
    "Statistics": ["statistics", "statistical analysis", "hypothesis testing", "statistical"],
    "A/B testing": ["a/b testing", "a/b tests", "experimentation", "experiments", "experiment design"],
    "Regression": ["regression", "linear regression", "logistic regression"],
    "Forecasting": ["forecasting", "time series", "forecast"],
    "Product analytics": ["product analytics", "funnel analysis", "cohort analysis", "retention analysis"],
    "Google Analytics": ["google analytics", "ga4"],
    # ML and AI
    "Machine learning": ["machine learning", "ml models", "predictive modeling", "predictive models"],
    "scikit-learn": ["scikit-learn", "sklearn"],
    "Deep learning": ["deep learning", "neural networks", "neural network"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow", "keras"],
    "NLP": ["nlp", "natural language processing", "text classification"],
    "LLMs": ["llm", "llms", "large language models", "large language model", "generative ai", "genai"],
    "Prompt engineering": ["prompt engineering", "prompting", "prompt design"],
    "RAG": ["rag", "retrieval-augmented generation", "retrieval augmented generation", "vector database",
            "vector databases", "embeddings"],
    "AI agents": ["ai agents", "ai agent", "agentic", "tool calling", "function calling", "langchain", "langgraph"],
    "LLM evaluation": ["llm evaluation", "evals", "eval set", "evaluation harness", "model evaluation"],
    "MLOps": ["mlops", "model deployment", "model monitoring"],
    "Streamlit": ["streamlit"],
    # ways of working
    "Stakeholder management": ["stakeholder", "stakeholders", "cross-functional", "cross functional"],
    "Communication": ["communication", "presenting", "presented", "present findings", "presentations", "storytelling", "written communication"],
    "Project management": ["project management", "roadmap", "prioritization", "prioritisation"],
    "Agile": ["agile", "scrum", "jira", "sprint", "sprints"],
    "Mentoring": ["mentoring", "mentored", "coaching"],
}

_PATTERNS = {
    name: re.compile(r"(?<![\w/+-])(" + "|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
                     + r")(?![\w/+])", re.IGNORECASE)
    for name, aliases in SKILLS.items()
}
# "R" alone is too ambiguous to match as a word, so it only matches through its aliases above,
# plus the common "R," / "R and Python" form in skill lists:
_R_IN_LIST = re.compile(r"(?:^|[,(/:]\s*|\band\s+)R(?=\s*(?:[,)/]|\band\b|$))", re.MULTILINE)

PREFERRED_HEADINGS = re.compile(
    r"^\s*(?:#+\s*)?(?:preferred|nice[- ]to[- ]have|bonus|pluses?|desired|it'?s a plus|good to have)\b",
    re.IGNORECASE)
ANY_HEADING = re.compile(r"^\s*(?:#+\s*\S|[A-Z][^.!?]{0,60}:\s*$)")


def find_skills(text: str) -> set[str]:
    """Canonical skills mentioned anywhere in `text`."""
    found = {name for name, pattern in _PATTERNS.items() if pattern.search(text)}
    if _R_IN_LIST.search(text):
        found.add("R")
    return found


def split_requirements(job_text: str) -> tuple[str, str]:
    """Split a job post into (required part, preferred part) using its section headings.

    Text under a heading such as "Preferred qualifications" or "Nice to have" is preferred;
    everything else counts as required. Inline phrases like "a plus" also mark a line as preferred.
    """
    required, preferred = [], []
    in_preferred = False
    for line in job_text.splitlines():
        if PREFERRED_HEADINGS.match(line):
            in_preferred = True
            preferred.append(line)
            continue
        if ANY_HEADING.match(line) and not line.lstrip().startswith(("-", "*", "•")):
            in_preferred = False
        if in_preferred or re.search(r"\b(a plus|is a bonus|nice to have|preferred)\b", line, re.IGNORECASE):
            preferred.append(line)
        else:
            required.append(line)
    return "\n".join(required), "\n".join(preferred)


@dataclass
class SkillComparison:
    required: list[str]
    preferred: list[str]
    matched_required: list[str]
    matched_preferred: list[str]
    missing_required: list[str]
    missing_preferred: list[str]
    resume_only: list[str] = field(default_factory=list)  # skills on the resume this job doesn't ask for

    @property
    def keyword_score(self) -> int:
        """0-100. Required skills count double. A job with no recognised skills scores 50 (unknown)."""
        total = 2 * len(self.required) + len(self.preferred)
        if total == 0:
            return 50
        got = 2 * len(self.matched_required) + len(self.matched_preferred)
        return round(100 * got / total)

    def to_dict(self) -> dict:
        return {
            "keyword_score": self.keyword_score,
            "matched_required": self.matched_required,
            "missing_required": self.missing_required,
            "matched_preferred": self.matched_preferred,
            "missing_preferred": self.missing_preferred,
            "on_resume_not_asked_for": self.resume_only,
        }


def compare(resume_text: str, job_text: str) -> SkillComparison:
    resume = find_skills(resume_text)
    req_text, pref_text = split_requirements(job_text)
    required = find_skills(req_text)
    preferred = find_skills(pref_text) - required
    return SkillComparison(
        required=sorted(required),
        preferred=sorted(preferred),
        matched_required=sorted(required & resume),
        matched_preferred=sorted(preferred & resume),
        missing_required=sorted(required - resume),
        missing_preferred=sorted(preferred - resume),
        resume_only=sorted(resume - required - preferred),
    )


def tier_for(score: int) -> str:
    """The fit tier used by the app and the eval."""
    if score >= 75:
        return "strong"
    if score >= 50:
        return "possible"
    return "stretch"
