"""Both agent loops, with fake Claude and Gemini clients. No API key needed."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from google.genai import errors as gerrors
from google.genai import types as gtypes

from agent import MatchAgent, MatchSession, create_agent, get_provider, has_api_key, load_jobs, model_name, read_resume, redact
from agent.gemini_agent import GeminiMatchAgent, gemini_tools
from agent.providers import friendly_error
from agent.report import to_dataframe, to_markdown

ROOT = Path(__file__).resolve().parent.parent
RESUME = redact(read_resume(ROOT / "sample_data" / "resume_data_analyst.md"))
JOBS = load_jobs(ROOT / "sample_data" / "jobs.csv")[:2]
SESSION = MatchSession(RESUME, JOBS)

GOOD = {"bullet": "Wrote SQL in BigQuery to build a weekly sales dataset for 120 stores",
        "resume_evidence": "Wrote SQL in BigQuery to build a weekly sales dataset covering 120 stores"}
BAD = {"bullet": "Built Tableau dashboards", "resume_evidence": "Built 4 Looker Studio dashboards"}


def _assess(job_id, score, bullet=GOOD):
    return {"job_id": job_id, "fit_score": score, "summary": "s", "matched_skills": ["SQL"],
            "missing_skills": ["Tableau"], "tailored_bullets": [bullet]}


# ---------- Claude ----------
class FakeClaude:
    """Replays scripted responses so the loop can be tested without an API key."""

    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return next(self.responses)


def _tool(name, args, call_id):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=args)


def _resp(content, stop):
    return SimpleNamespace(content=content, stop_reason=stop, usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def test_claude_loop_fixes_ungrounded_bullet_and_ranks():
    fake = FakeClaude([
        _resp([_tool("list_jobs", {}, "t1"), _tool("read_resume", {}, "t2")], "tool_use"),
        _resp([_tool("submit_assessment", _assess("J1", 60, BAD), "t3"),
               _tool("submit_assessment", _assess("J2", 85), "t4")], "tool_use"),
        _resp([_tool("submit_assessment", _assess("J1", 60), "t5")], "tool_use"),
        _resp([SimpleNamespace(type="text", text="J2 is your best match.")], "end_turn"),
    ])
    result = MatchAgent(SESSION, client=fake).ask("Match my jobs")
    assert result.answer == "J2 is your best match."
    assert [a.job_id for a in result.assessments] == ["J2", "J1"]  # best first
    assert result.rejected_bullets == 1 and result.turns == 4
    rejected = fake.calls[2]["messages"][-1]["content"][0]
    assert rejected["is_error"] and "Tableau" in rejected["content"]
    assert fake.calls[0]["model"] == "claude-opus-5-5"
    assert "[EMAIL]" in fake.calls[1]["messages"][-1]["content"][1]["content"]  # redacted resume was sent


def test_claude_step_limit_leaves_valid_history():
    fake = FakeClaude([_resp([_tool("list_jobs", {}, f"t{i}")], "tool_use") for i in range(3)])
    agent = MatchAgent(SESSION, client=fake, max_turns=3)
    result = agent.ask("Match")
    assert "step limit" in result.answer and agent.messages[-1]["role"] == "assistant"


# ---------- Gemini ----------
class FakeGemini:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        item = next(self.responses)
        if isinstance(item, Exception):
            raise item
        return item


def _gresp(parts, finish="STOP"):
    return gtypes.GenerateContentResponse(
        candidates=[gtypes.Candidate(content=gtypes.Content(role="model", parts=parts), finish_reason=finish)],
        usage_metadata=gtypes.GenerateContentResponseUsageMetadata(
            prompt_token_count=10, candidates_token_count=5, thoughts_token_count=2),
    )


def _gcall(name, args, call_id):
    return gtypes.Part(function_call=gtypes.FunctionCall(id=call_id, name=name, args=args))


def _busy():
    return gerrors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})


def test_gemini_tools_match_claude_tools():
    decls = gemini_tools()[0].function_declarations
    assert [d.name for d in decls] == ["list_jobs", "read_resume", "read_job", "compare_skills", "submit_assessment"]
    assert "additionalProperties" not in str(decls[4].parameters_json_schema)


def test_gemini_loop_runs_tools_then_answers():
    fake = FakeGemini([
        _gresp([_gcall("submit_assessment", _assess("J1", 70, BAD), "c1")]),
        _gresp([_gcall("submit_assessment", _assess("J1", 70), "c2")]),
        _gresp([gtypes.Part(text="thinking", thought=True), gtypes.Part(text="Done.")]),
    ])
    result = GeminiMatchAgent(SESSION, client=fake, model="gemini-test").ask("Match")
    assert result.answer == "Done." and result.assessments[0].tier == "possible"
    first = fake.calls[1]["contents"][-1].parts[0].function_response
    assert "error" in first.response and "Tableau" in first.response["error"]
    assert result.rejected_bullets == 1 and result.output_tokens == 21


def test_gemini_retries_then_falls_back():
    sleeps = []
    fake = FakeGemini([_busy(), _busy(), _busy(), _gresp([gtypes.Part(text="ok")])])
    agent = GeminiMatchAgent(SESSION, client=fake, model="main", fallback_model="lite", max_attempts=3,
                             sleep=sleeps.append)
    result = agent.ask("Match")
    assert result.model == "lite" and len(sleeps) == 2 and sleeps[1] > sleeps[0]


def test_gemini_failure_rewinds_history():
    fake = FakeGemini([_gresp([gtypes.Part(text="first")])] + [_busy()] * 6)
    agent = GeminiMatchAgent(SESSION, client=fake, model="main", fallback_model="lite", sleep=lambda s: None)
    agent.ask("one")
    with pytest.raises(gerrors.ServerError):
        agent.ask("two")
    assert [c.role for c in agent.contents] == ["user", "model"]


def test_gemini_blocked_response():
    result = GeminiMatchAgent(SESSION, client=FakeGemini([_gresp([gtypes.Part(text="")], "SAFETY")])).ask("x")
    assert result.answer.startswith("Sorry")


# ---------- providers and reports ----------
def test_provider_switch(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert get_provider() == "gemini" and has_api_key() and model_name() == "gemini-3.8-flash"
    assert isinstance(create_agent(SESSION), GeminiMatchAgent)
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert isinstance(create_agent(SESSION), MatchAgent)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValueError):
        get_provider()


def test_friendly_errors():
    assert "busy" in friendly_error(_busy())
    assert "went wrong" in friendly_error(ValueError("boom"))


def test_report_outputs():
    fake = FakeClaude([_resp([_tool("submit_assessment", _assess("J2", 85), "t1")], "tool_use"),
                       _resp([SimpleNamespace(type="text", text="Summary")], "end_turn")])
    result = MatchAgent(SESSION, client=fake).ask("Match")
    df = to_dataframe(result.assessments)
    assert list(df["Fit"]) == [85] and df["Tier"][0] == "strong"
    md = to_markdown(result)
    assert "85/100 (strong)" in md and "BigQuery" in md
