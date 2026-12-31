"""Toolbelt for the LangGraph Profile Matching Agent.

Integrates:
1. All 4 Milestone 1 file system tools (``read_file``, ``list_files``,
   ``write_file``, ``search_in_file``) from ``../llm-file-assistant/fs_tools.py``
2. Milestone 2 RAG search engine (``ResumeRAGPipeline``, ``JobMatcher``) from
   ``../rag-profile-matching/``
3. Three new agentic tools required for Milestone 3:
   - ``extract_requirements(jd: str) -> dict``
   - ``compare_candidates(candidate_ids: list[str], ...) -> dict``
   - ``generate_interview_questions(candidate_id: str, ...) -> dict``
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parent
M1_DIR = PROJECT_DIR.parent / "llm-file-assistant"
M2_DIR = PROJECT_DIR.parent / "rag-profile-matching"

for sibling in (M1_DIR, M2_DIR):
    if sibling.exists() and str(sibling) not in sys.path:
        sys.path.insert(0, str(sibling))

# Milestone 1 tools
from fs_tools import list_files, read_file, search_in_file, write_file  # noqa: E402, F401

# Milestone 2 RAG & matching tools
from job_matcher import JobMatcher  # noqa: E402
from resume_rag import (  # noqa: E402
    ResumeRAGPipeline,
    extract_metadata,
    extract_skills,
    parse_sections,
)

DEFAULT_RESUMES_DIR = M2_DIR / "resumes"
DEFAULT_CHROMA_DIR = PROJECT_DIR / "chroma_db"


def extract_requirements(jd: str) -> dict[str, Any]:
    """Parse a job description or refinement request into must-have vs nice-to-have criteria.

    Args:
        jd: Free-text job description or natural-language requirement query.

    Returns:
        Dictionary with ``role_title``, ``must_have_skills``, ``nice_to_have_skills``,
        ``min_experience_years``, ``preferred_education``, and ``all_skills``.
    """
    text = (jd or "").strip()
    if not text:
        return {
            "role_title": "Unspecified Role",
            "must_have_skills": [],
            "nice_to_have_skills": [],
            "min_experience_years": None,
            "preferred_education": None,
            "all_skills": [],
        }

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    role_title = lines[0].lstrip("#").strip()[:80] if lines else "Target Role"
    if len(role_title.split()) > 10 or role_title.lower().startswith(("find ", "show ", "looking ", "need ")):
        role_match = re.search(
            r"(?:for|as|hire|find)\s+(?:a|an)?\s*([A-Z][a-zA-Z0-9 /+-]{3,40}?(?:Engineer|Developer|Scientist|Manager|Architect|Analyst|Lead))",
            text,
            re.IGNORECASE,
        )
        if role_match:
            role_title = role_match.group(1).strip().title()

    # Minimum experience years
    years_matches = re.findall(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)", text, re.IGNORECASE)
    min_years = float(years_matches[0]) if years_matches else None

    # Preferred education
    edu_match = re.search(r"\b(Ph\.?D|Master'?s?|M\.?S\.?|Bachelor'?s?|B\.?S\.?|B\.?Tech)\b", text, re.IGNORECASE)
    preferred_edu = edu_match.group(1) if edu_match else None

    # Split inline clauses such as "...Docker. Nice to have: AWS, Redis." before bucketing
    expanded_lines: list[str] = []
    for raw_ln in lines:
        parts = re.split(r"(?<=[.!?])\s+(?=(?:nice[\s-]to[\s-]have|bonus|preferred|good to have|must[\s-]have|required)\b)", raw_ln, flags=re.I)
        expanded_lines.extend(p.strip() for p in parts if p.strip())

    # Split lines into must-have vs nice-to-have buckets using cues
    must_lines: list[str] = []
    nice_lines: list[str] = []
    bucket = "must"

    for line in expanded_lines:
        low = line.lower()
        if any(cue in low for cue in ("nice to have", "nice-to-have", "bonus", "preferred", "good to have", "plus")):
            if ":" in line and low.endswith(":"):
                bucket = "nice"
                continue
            nice_lines.append(line)
            continue
        if any(cue in low for cue in ("must have", "must-have", "requirements", "required", "mandatory")):
            bucket = "must"
            must_lines.append(line)
            continue
        if any(cue in low for cue in ("familiarity with", "exposure to", "ideally")):
            nice_lines.append(line)
            continue
        if bucket == "nice":
            nice_lines.append(line)
        else:
            must_lines.append(line)

    must_skills = extract_skills("\n".join(must_lines))
    nice_skills = [s for s in extract_skills("\n".join(nice_lines)) if s not in must_skills]
    all_skills = list(dict.fromkeys(must_skills + nice_skills))

    # If the user wrote a short plain query like "Find me candidates with React and 3+ years",
    # keep all detected skills as must-haves.
    if not must_skills and nice_skills and len(lines) <= 2:
        must_skills = nice_skills
        nice_skills = []

    return {
        "role_title": role_title,
        "must_have_skills": sorted(must_skills),
        "nice_to_have_skills": sorted(nice_skills),
        "min_experience_years": min_years,
        "preferred_education": preferred_edu,
        "all_skills": sorted(all_skills),
    }


def _resolve_candidate(identifier: str, shortlist: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Resolve a candidate by name, resume path, slug, or 1-based rank string."""
    token = identifier.strip().lower()
    if not token:
        return None
    if token.isdigit():
        idx = int(token) - 1
        if 0 <= idx < len(shortlist):
            return shortlist[idx]

    # Exact match first
    for cand in shortlist:
        name = str(cand.get("candidate_name", "")).lower()
        path = str(cand.get("resume_path", "")).lower()
        if token == name or token == path or token == Path(path).stem:
            return cand

    # Substring match (e.g. "John", "Jane", "Ananya")
    for cand in shortlist:
        name = str(cand.get("candidate_name", "")).lower()
        path = str(cand.get("resume_path", "")).lower()
        if token in name or token in path:
            return cand
    return None


def compare_candidates(
    candidate_ids: list[str],
    shortlist: list[dict[str, Any]],
    requirements: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare two or more shortlisted candidates side by side.

    Args:
        candidate_ids: List of candidate names, slugs, paths, or 1-based ranks.
        shortlist: Current ranked candidate shortlist from agent state.
        requirements: Optional parsed requirements dict for must-have vs nice-to-have breakdown.

    Returns:
        Structured comparison dict with ``candidates``, ``markdown_table``,
        ``shared_skills``, ``unique_skills``, ``winner``, and ``explanation``.
    """
    reqs = requirements or {}
    must_set = set(reqs.get("must_have_skills", []))
    nice_set = set(reqs.get("nice_to_have_skills", []))

    selected: list[dict[str, Any]] = []
    missing_ids: list[str] = []
    seen_paths: set[str] = set()
    for cid in candidate_ids:
        cand = _resolve_candidate(cid, shortlist)
        if cand is None:
            missing_ids.append(cid)
            continue
        if cand["resume_path"] not in seen_paths:
            selected.append(cand)
            seen_paths.add(cand["resume_path"])

    if len(selected) < 2:
        return {
            "success": False,
            "error": "Need at least 2 valid candidates from the shortlist to compare.",
            "missing_ids": missing_ids,
        }

    skill_sets = [set(c.get("all_candidate_skills", c.get("matched_skills", []))) for c in selected]
    shared_skills = sorted(set.intersection(*skill_sets)) if skill_sets else []

    rows: list[dict[str, Any]] = []
    for idx, cand in enumerate(selected):
        c_skills = skill_sets[idx]
        other_union = set().union(*(s for j, s in enumerate(skill_sets) if j != idx))
        unique = sorted(c_skills - other_union)
        must_hit = sorted(must_set & c_skills) if must_set else []
        nice_hit = sorted(nice_set & c_skills) if nice_set else []
        rows.append(
            {
                "candidate_name": cand["candidate_name"],
                "resume_path": cand["resume_path"],
                "match_score": cand["match_score"],
                "semantic_score": cand.get("semantic_score", 0.0),
                "keyword_score": cand.get("keyword_score", 0.0),
                "experience_years": cand.get("experience_years", 0.0),
                "degree_level": cand.get("degree_level", "Other"),
                "matched_skills": cand.get("matched_skills", []),
                "must_have_hits": must_hit,
                "nice_to_have_hits": nice_hit,
                "unique_skills": unique[:8],
                "gaps": cand.get("gaps", []),
                "strengths": cand.get("strengths", []),
            }
        )

    rows_sorted = sorted(rows, key=lambda r: r["match_score"], reverse=True)
    winner = rows_sorted[0]
    runner_up = rows_sorted[1]

    # Build Markdown table
    headers = ["Metric"] + [r["candidate_name"] for r in rows_sorted]
    md_lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
        "| Match Score | " + " | ".join(f"**{r['match_score']}/100**" for r in rows_sorted) + " |",
        "| Semantic / Keyword | " + " | ".join(f"{r['semantic_score']:.1f} / {r['keyword_score']:.1f}" for r in rows_sorted) + " |",
        "| Experience | " + " | ".join(f"{r['experience_years']:g} yrs" for r in rows_sorted) + " |",
        "| Degree | " + " | ".join(r["degree_level"] for r in rows_sorted) + " |",
        "| Matched Skills | " + " | ".join(str(len(r["matched_skills"])) for r in rows_sorted) + " |",
        "| Gaps | " + " | ".join((", ".join(r["gaps"][:3]) or "None") for r in rows_sorted) + " |",
        "| Unique Edge | " + " | ".join((", ".join(r["unique_skills"][:3]) or "—") for r in rows_sorted) + " |",
    ]
    markdown_table = "\n".join(md_lines)

    # Clear head-to-head explanation
    reasons: list[str] = []
    score_diff = winner["match_score"] - runner_up["match_score"]
    headline = (
        f"**{winner['candidate_name']}** ranked ahead of **{runner_up['candidate_name']}** "
        f"({winner['match_score']} vs {runner_up['match_score']}, +{score_diff} pts)"
    )
    if winner["keyword_score"] > runner_up["keyword_score"]:
        reasons.append(
            f"higher keyword/skill coverage ({winner['keyword_score']:.1f} vs {runner_up['keyword_score']:.1f})"
        )
    if winner["semantic_score"] > runner_up["semantic_score"]:
        reasons.append(
            f"stronger semantic relevance ({winner['semantic_score']:.1f} vs {runner_up['semantic_score']:.1f})"
        )
    if winner["experience_years"] > runner_up["experience_years"]:
        reasons.append(
            f"more experience ({winner['experience_years']:g} yrs vs {runner_up['experience_years']:g} yrs)"
        )
    if winner["unique_skills"]:
        reasons.append(f"differentiating skills: {', '.join(winner['unique_skills'][:5])}")

    explanation = f"{headline} — {'; '.join(reasons)}." if reasons else f"{headline}."

    return {
        "success": True,
        "candidates": rows_sorted,
        "shared_skills": shared_skills,
        "winner": winner["candidate_name"],
        "markdown_table": markdown_table,
        "explanation": explanation,
        "missing_ids": missing_ids,
    }


def generate_interview_questions(
    candidate_id: str,
    shortlist: list[dict[str, Any]],
    requirements: dict[str, Any] | None = None,
    resumes_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate role-specific screening interview questions grounded in a candidate's resume.

    Args:
        candidate_id: Candidate name, resume path, slug, or 1-based rank.
        shortlist: Current shortlisted candidates.
        requirements: Optional parsed requirements dict.
        resumes_dir: Base directory for reading full resume text if needed.

    Returns:
        Structured dictionary with categorized interview questions.
    """
    cand = _resolve_candidate(candidate_id, shortlist)
    if cand is None:
        return {
            "success": False,
            "error": f"Candidate '{candidate_id}' not found in current shortlist.",
        }

    reqs = requirements or {}
    role_title = reqs.get("role_title", "this role")
    matched = cand.get("matched_skills", [])
    gaps = cand.get("gaps", [])
    exp_years = cand.get("experience_years", 0)
    top_skills = matched[:3] if matched else ["your core tech stack"]

    # Read full resume via Milestone 1 read_file for grounded experience questions
    resume_path = Path(cand["resume_path"])
    if not resume_path.exists() and resumes_dir:
        resume_path = resumes_dir / resume_path.name
    excerpt_line = ""
    if resume_path.exists():
        doc = read_file(str(resume_path))
        if doc.get("success"):
            sections = parse_sections(doc["content"])
            exp_lines = [
                ln.lstrip("-* ").strip()
                for ln in sections.get("Experience", "").splitlines()
                if ln.strip().startswith(("-", "*"))
            ]
            if exp_lines:
                excerpt_line = exp_lines[0][:140]

    technical = [
        f"You listed **{top_skills[0]}** as a core strength — walk through a production architecture decision where it solved a scaling or reliability bottleneck.",
        f"How do you design automated testing, observability, and rollback safety when shipping services using {', '.join(top_skills[:2])}?",
    ]
    if len(top_skills) >= 3:
        technical.append(
            f"How did you integrate **{top_skills[2]}** into your workflow, and what trade-offs did you evaluate against alternatives?"
        )

    gap_probing = (
        [
            f"This role highlights **{g}**, which didn't appear prominently on your resume — what hands-on exposure do you have, and how would you ramp up quickly?"
            for g in gaps[:3]
        ]
        if gaps
        else [
            f"Your profile covers all target skills for {role_title}. Which area would you still want to deepen most in your first 90 days?"
        ]
    )

    experience_deep_dive = [
        (
            f"Your resume mentions: *\"{excerpt_line}\"* — what was your individual ownership, key metric, and hardest bug or trade-off on that project?"
            if excerpt_line
            else f"Across your {exp_years:g} years of experience, walk through the project with the highest measurable business or latency impact."
        ),
        "Tell me about a time a production incident changed how your team designed or monitored systems afterward.",
    ]

    behavioral = [
        f"Why are you excited about transitioning into a **{role_title}** role at this stage of your career?",
        "Describe a technical disagreement with a teammate or stakeholder and how you reached a data-driven resolution.",
    ]

    return {
        "success": True,
        "candidate_name": cand["candidate_name"],
        "resume_path": cand["resume_path"],
        "match_score": cand["match_score"],
        "categories": {
            "Technical Depth": technical,
            "Gap & Ramp-Up Probing": gap_probing,
            "Resume & System Deep-Dive": experience_deep_dive,
            "Behavioral & Role Fit": behavioral,
        },
    }


def create_rag_search_tool(
    resumes_dir: str | Path = DEFAULT_RESUMES_DIR,
    chroma_dir: str | Path = DEFAULT_CHROMA_DIR,
    collection_name: str = "agentic_resumes_rag",
    embedder_provider: str = "chroma",
    in_memory: bool = False,
) -> tuple[ResumeRAGPipeline, JobMatcher]:
    """Initialize and index Milestone 2's ChromaDB RAG pipeline + hybrid matcher."""
    rag = ResumeRAGPipeline(
        resumes_dir=resumes_dir,
        chroma_dir=chroma_dir,
        collection_name=collection_name,
        embedder_provider=embedder_provider,
        in_memory=in_memory,
    )
    existing_files = [
        p for p in Path(resumes_dir).iterdir() if p.is_file() and p.suffix.lower() in {".pdf", ".docx", ".txt"}
    ]
    unique_indexed = len(rag.list_candidates())
    if rag.collection.count() == 0 or unique_indexed != len(existing_files):
        rag.build_index(reset=True)
    matcher = JobMatcher(rag)
    return rag, matcher


def rag_search_resumes(
    matcher: JobMatcher,
    query: str,
    requirements: dict[str, Any] | None = None,
    top_k: int = 10,
    alpha: float = 0.60,
) -> dict[str, Any]:
    """Execute Milestone 2 hybrid semantic + keyword search with requirements."""
    reqs = requirements or {}
    result = matcher.match(
        job_description=query,
        top_k=top_k,
        alpha=alpha,
        must_have_skills=reqs.get("must_have_skills") or None,
        min_experience_years=reqs.get("min_experience_years"),
        mode="hybrid",
    )
    # Normalize absolute paths into clean workspace-relative paths for readable reports
    for match in result.get("top_matches", []):
        raw_path = Path(str(match.get("resume_path", "")))
        for base in (PROJECT_DIR, PROJECT_DIR.parent):
            try:
                match["resume_path"] = str(raw_path.resolve().relative_to(base.resolve())).replace("\\", "/")
                break
            except ValueError:
                continue
    return result
