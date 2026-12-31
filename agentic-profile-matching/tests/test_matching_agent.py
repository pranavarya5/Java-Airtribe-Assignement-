"""Automated pytest suite for Agentic Profile Matching (LangGraph + Tools + Scenarios)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_tools import (  # noqa: E402
    compare_candidates,
    extract_requirements,
    generate_interview_questions,
    list_files,
    read_file,
    search_in_file,
    write_file,
)
from matching_agent import ProfileMatchingAgent  # noqa: E402


@pytest.fixture(scope="module")
def agent() -> ProfileMatchingAgent:
    return ProfileMatchingAgent(
        collection_name="test_agentic_m2",
        embedder_provider="tfidf",
        in_memory=True,
    )


class TestAgentTools:
    def test_milestone_1_tools_imported(self) -> None:
        assert all(callable(fn) for fn in (read_file, list_files, write_file, search_in_file))

    def test_extract_requirements_splits_must_and_nice(self) -> None:
        jd = """Senior Python Backend Engineer
Requirements:
- 5+ years experience with Python, FastAPI, PostgreSQL, and Docker.
Nice to have:
- Kubernetes, Redis, Kafka
"""
        reqs = extract_requirements(jd)
        assert reqs["min_experience_years"] == 5.0
        assert "Python" in reqs["must_have_skills"]
        assert "FastAPI" in reqs["must_have_skills"]
        assert "Kubernetes" in reqs["nice_to_have_skills"]
        assert "Redis" in reqs["nice_to_have_skills"]

    def test_compare_and_interview_tools(self, agent: ProfileMatchingAgent) -> None:
        agent.reset()
        out = agent.ask("Find me candidates with Python and FastAPI and 5+ years experience")
        assert len(out["shortlist"]) >= 2

        top2 = [c["candidate_name"] for c in out["shortlist"][:2]]
        comp = compare_candidates(top2, out["shortlist"], out["requirements"])
        assert comp["success"] is True
        assert "|" in comp["markdown_table"]
        assert comp["winner"] in top2

        qs = generate_interview_questions(top2[0], out["shortlist"], out["requirements"], resumes_dir=agent.resumes_dir)
        assert qs["success"] is True
        assert "Technical Depth" in qs["categories"]
        assert "Gap & Ramp-Up Probing" in qs["categories"]


class TestLangGraphWorkflow:
    def test_mermaid_diagram_contains_all_nodes(self, agent: ProfileMatchingAgent) -> None:
        mermaid = agent.get_mermaid_diagram()
        for node in ("parse_jd", "extract_requirements", "search_resumes", "rank_candidates", "generate_report", "human_feedback_loop"):
            assert node in mermaid

    def test_conversational_react_search_and_compare(self, agent: ProfileMatchingAgent) -> None:
        agent.reset()
        r1 = agent.ask("Find me candidates with React and 3+ years experience")
        assert r1["intent"] == "new_search"
        assert len(r1["shortlist"]) >= 3
        for c in r1["shortlist"]:
            assert c["experience_years"] >= 3.0
            assert "React" in c["all_candidate_skills"]

        r2 = agent.ask("Compare the top 3 matches side by side")
        assert r2["intent"] == "compare"
        assert "| Match Score |" in r2["response"]

    def test_iterative_refinement_reports_rank_changes(self, agent: ProfileMatchingAgent) -> None:
        agent.reset()
        r1 = agent.ask("Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, PostgreSQL, Docker.")
        initial_count = len(r1["shortlist"])
        assert initial_count >= 3

        r2 = agent.ask("Now require Kubernetes and 6+ years experience")
        assert r2["intent"] == "refine"
        assert len(r2["rank_changes"]) >= 1
        assert "Ranking Changes After Refinement" in r2["response"]
        for c in r2["shortlist"]:
            assert c["experience_years"] >= 6.0
            assert "Kubernetes" in c["all_candidate_skills"]

    def test_human_feedback_loop_triggers_re_ranking(self, agent: ProfileMatchingAgent) -> None:
        agent.reset()
        out = agent.ask(
            "Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, PostgreSQL.",
            human_feedback="Also require AWS and 6+ years experience",
        )
        assert any("looping to extract_requirements" in step for step in out["trace"])
        assert out["requirements"]["min_experience_years"] == 6.0
        assert "AWS" in out["requirements"]["must_have_skills"]

    def test_pairwise_explanation_and_interview_questions(self, agent: ProfileMatchingAgent) -> None:
        agent.reset()
        agent.ask("Senior ML Scientist with 4+ years experience in Python, PyTorch, Machine Learning, NLP.")
        why = agent.ask("Why did Jane rank higher than Rohan?")
        assert why["intent"] == "explain_pair"
        assert "Jane" in why["response"] and "Rohan" in why["response"]

        qs = agent.ask("Generate interview questions for Rohan Mehta")
        assert qs["intent"] == "interview_questions"
        assert "Technical Depth" in qs["response"]

    def test_save_report_uses_m1_write_file(self, agent: ProfileMatchingAgent, tmp_path: Path) -> None:
        agent.reset()
        agent.ask("Find me candidates with Java and Spring Boot and 3+ years experience")
        dest = tmp_path / "java_report.md"
        out = agent.ask(f"Save report to {dest}")
        assert dest.exists()
        assert "Match Report" in dest.read_text(encoding="utf-8")
        assert "Saved report" in out["response"]
