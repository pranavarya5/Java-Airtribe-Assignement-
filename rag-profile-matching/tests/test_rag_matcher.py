"""Automated tests for resume_rag.py, job_matcher.py, and evaluate.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import evaluate  # noqa: E402
from job_matcher import JobMatcher, parse_requirement_filter  # noqa: E402
from resume_rag import (  # noqa: E402
    ResumeRAGPipeline,
    chunk_resume_by_section,
    extract_metadata,
    extract_skills,
    parse_sections,
)

RESUMES_DIR = PROJECT_ROOT / "resumes"
JDS_DIR = PROJECT_ROOT / "job_descriptions"


@pytest.fixture(scope="module")
def tfidf_rag() -> ResumeRAGPipeline:
    """Fast in-memory ChromaDB index using TF-IDF+SVD embeddings for deterministic tests."""
    rag = ResumeRAGPipeline(
        resumes_dir=RESUMES_DIR,
        collection_name="test_resumes_rag",
        embedder_provider="tfidf",
        in_memory=True,
    )
    stats = rag.build_index(reset=True)
    assert stats["resumes_indexed"] == 32
    assert stats["chunks_indexed"] > 32
    return rag


class TestChunkingAndMetadata:
    def test_parse_sections_preserves_key_headings(self) -> None:
        sample = """Alice Example
Senior Backend Engineer
Email: alice@example.com | Location: Austin, TX | Experience: 6 years

PROFESSIONAL SUMMARY
Experienced Python engineer.

TECHNICAL SKILLS
- Languages: Python, SQL

WORK EXPERIENCE
Senior Engineer | Acme (2022 - Present)
- Built FastAPI microservices.

EDUCATION
B.S. in Computer Science, MIT (2019)
"""
        sections = parse_sections(sample)
        assert {"Summary", "Skills", "Experience", "Education"}.issubset(sections.keys())

    def test_chunking_attaches_section_and_candidate_metadata(self) -> None:
        sample = (RESUMES_DIR / "resume_david_kim.txt").read_text(encoding="utf-8")
        meta = extract_metadata(sample, "resumes/resume_david_kim.txt")
        chunks = chunk_resume_by_section(sample, "resumes/resume_david_kim.txt", metadata=meta)
        assert len(chunks) >= 3
        section_names = {c.section for c in chunks}
        assert "Skills" in section_names
        assert "Experience" in section_names
        assert "Education" in section_names
        for c in chunks:
            assert c.metadata["candidate_name"] == "David Kim"
            assert c.metadata["experience_years"] == 5.0

    def test_extract_skills_no_false_go_positive(self) -> None:
        skills = extract_skills("Strong Google Cloud and MongoDB background with good communication.")
        assert "Go" not in skills
        assert "MongoDB" in skills
        assert "GCP" in skills

    def test_extract_metadata_degree_levels(self) -> None:
        meta = extract_metadata(
            "Jane\nScientist\nExperience: 5 years\n\nEDUCATION\nPh.D. in Machine Learning, CMU (2020)",
            "resumes/jane.txt",
        )
        assert meta["degree_level"] == "PhD"
        assert meta["experience_years"] == 5.0


class TestRAGPipelineAndMatcher:
    def test_dataset_sizes(self) -> None:
        resumes = [p for p in RESUMES_DIR.iterdir() if p.is_file()]
        assert len(resumes) >= 30
        jds = list(JDS_DIR.glob("jd_*.txt"))
        assert len(jds) >= 5

    def test_requirement_filter_parser(self) -> None:
        min_yrs, skills = parse_requirement_filter("5+ years Python, FastAPI")
        assert min_yrs == 5.0
        assert "Python" in skills and "FastAPI" in skills

    def test_output_format_matches_assignment_schema(self, tfidf_rag: ResumeRAGPipeline) -> None:
        matcher = JobMatcher(tfidf_rag)
        jd_text = (JDS_DIR / "jd_ml_data_scientist.txt").read_text(encoding="utf-8")
        result = matcher.match(jd_text, top_k=10, mode="hybrid")

        assert "job_description" in result
        assert "top_matches" in result
        assert len(result["top_matches"]) == 10
        required_keys = {
            "candidate_name",
            "resume_path",
            "match_score",
            "matched_skills",
            "relevant_excerpts",
            "reasoning",
        }
        scores = []
        for match in result["top_matches"]:
            assert required_keys.issubset(match.keys())
            assert 0 <= match["match_score"] <= 100
            assert isinstance(match["matched_skills"], list)
            assert len(match["relevant_excerpts"]) >= 1
            assert len(match["reasoning"]) > 10
            scores.append(match["match_score"])
        assert scores == sorted(scores, reverse=True)

    def test_must_have_filter_enforces_experience_and_skills(self, tfidf_rag: ResumeRAGPipeline) -> None:
        matcher = JobMatcher(tfidf_rag)
        jd_text = (JDS_DIR / "jd_senior_python_backend.txt").read_text(encoding="utf-8")
        result = matcher.match(jd_text, top_k=10, requirement_filter="5+ years Python, FastAPI")
        assert len(result["top_matches"]) >= 3
        for m in result["top_matches"]:
            assert m["experience_years"] >= 5.0
            assert "Python" in m["matched_skills"]
            assert "FastAPI" in m["matched_skills"]

    def test_java_jd_retrieves_java_candidates_first(self, tfidf_rag: ResumeRAGPipeline) -> None:
        matcher = JobMatcher(tfidf_rag)
        jd_text = (JDS_DIR / "jd_java_fintech_backend.txt").read_text(encoding="utf-8")
        result = matcher.match(jd_text, top_k=5, mode="hybrid")
        top3 = {m["candidate_name"] for m in result["top_matches"][:3]}
        expected = {"David Kim", "Karthik Rao", "Sara Lindqvist", "Aditya Verma", "Giulia Ferrari"}
        assert len(top3 & expected) >= 3

    def test_evaluation_metrics_are_high(self, tfidf_rag: ResumeRAGPipeline) -> None:
        ground_truth = json.loads((JDS_DIR / "ground_truth.json").read_text(encoding="utf-8"))
        matcher = JobMatcher(tfidf_rag)
        res = evaluate.evaluate_mode(matcher, ground_truth, mode="hybrid", alpha=0.60)
        assert res["summary"]["hit_at_1"] >= 0.80
        assert res["summary"]["recall_at_5"] >= 0.70
        assert res["summary"]["avg_latency_ms"] >= 0.0

