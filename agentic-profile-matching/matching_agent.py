"""Part A, B & C: LangGraph-based Agentic Profile Matching system.

Graph Structure:
    START -> parse_jd -> extract_requirements -> search_resumes -> rank_candidates
          -> generate_report -> human_feedback_loop -> END
    (with conditional follow-up routing from parse_jd -> generate_report for
    comparisons, pairwise explanations, interview questions, and saving reports,
    plus a feedback loop edge from human_feedback_loop -> extract_requirements
    when iterative refinement is requested inside the same graph execution.)

Reuses:
- Milestone 1 file system tools (``read_file``, ``list_files``, ``write_file``, ``search_in_file``)
- Milestone 2 ChromaDB RAG & hybrid matching engine
- New agent tools: ``extract_requirements``, ``compare_candidates``, ``generate_interview_questions``
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal, TypedDict

from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph

from agent_tools import (
    DEFAULT_CHROMA_DIR,
    DEFAULT_RESUMES_DIR,
    PROJECT_DIR,
    compare_candidates,
    create_rag_search_tool,
    extract_metadata,
    extract_requirements,
    extract_skills,
    generate_interview_questions,
    parse_sections,
    rag_search_resumes,
    read_file,
    write_file,
)

load_dotenv(PROJECT_DIR / ".env")


class AgentState(TypedDict, total=False):
    """Typed LangGraph state persisted across multi-turn conversations."""

    conversation_history: list[dict[str, str]]
    user_query: str
    intent: str
    job_description: str
    requirements: dict[str, Any]
    previous_shortlist: list[dict[str, Any]]
    search_results: list[dict[str, Any]]
    shortlist: list[dict[str, Any]]
    rank_changes: list[str]
    screening_rounds: dict[str, Any]
    comparison: dict[str, Any]
    interview_questions: dict[str, Any]
    report_markdown: str
    reasoning_trace: list[str]
    human_feedback: str | None
    refine_from_feedback: bool
    assistant_response: str
    saved_report_path: str | None
    iteration: int


def _classify_intent(query: str, has_shortlist: bool) -> str:
    """Detect user intent from natural language query."""
    low = query.lower().strip()
    if low in {"help", "?", "commands"}:
        return "help"
    if any(cue in low for cue in ("save report", "export report", "write report", "save to output")):
        return "save_report"
    if any(cue in low for cue in ("multi-round", "multi round", "3-round", "three round", "full screening", "hire/no-hire", "100 resumes")):
        return "multi_round_screen"
    if any(cue in low for cue in ("interview question", "screening question", "questions for", "ask in interview")):
        return "interview_questions"
    if has_shortlist and re.search(r"why\s+(?:did|is|does)\s+.+?\s+(?:rank|score|higher|better|above)", low):
        return "explain_pair"
    if has_shortlist and any(cue in low for cue in ("compare", "side by side", "side-by-side", "head to head", "vs ")):
        return "compare"
    if has_shortlist and any(
        cue in low
        for cue in (
            "also require", "now require", "add requirement", "add skill",
            "change to", "filter by", "prefer ", "bonus ", "nice to have",
            "nice-to-have", "refine", "adjust", "bump to", "require ",
            "must have", "must-have", "raise experience", "only ", "instead",
        )
    ):
        return "refine"
    return "new_search"


def _merge_requirements(base: dict[str, Any], delta_query: str) -> dict[str, Any]:
    """Merge an iterative refinement query into existing job requirements."""
    updated = {
        "role_title": base.get("role_title", "Target Role"),
        "must_have_skills": list(base.get("must_have_skills", [])),
        "nice_to_have_skills": list(base.get("nice_to_have_skills", [])),
        "min_experience_years": base.get("min_experience_years"),
        "preferred_education": base.get("preferred_education"),
        "all_skills": list(base.get("all_skills", [])),
    }
    low = delta_query.lower()

    # Detect explicit removals ("remove Docker", "drop AWS")
    remove_match = re.search(r"(?:remove|drop|without)\s+([a-zA-Z0-9+#.\s,]+)", delta_query, re.I)
    if remove_match:
        removed = set(extract_skills(remove_match.group(1)))
        updated["must_have_skills"] = [s for s in updated["must_have_skills"] if s not in removed]
        updated["nice_to_have_skills"] = [s for s in updated["nice_to_have_skills"] if s not in removed]

    # Detect updated experience requirement
    years_match = re.search(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)", delta_query, re.I)
    if years_match:
        updated["min_experience_years"] = float(years_match.group(1))

    # Extract skills mentioned in refinement
    new_skills = extract_skills(delta_query)
    if remove_match:
        removed = set(extract_skills(remove_match.group(1)))
        new_skills = [s for s in new_skills if s not in removed]

    is_nice = any(cue in low for cue in ("nice to have", "nice-to-have", "bonus", "prefer", "preferred", "plus"))
    for skill in new_skills:
        if is_nice:
            if skill not in updated["must_have_skills"] and skill not in updated["nice_to_have_skills"]:
                updated["nice_to_have_skills"].append(skill)
        else:
            if skill not in updated["must_have_skills"]:
                updated["must_have_skills"].append(skill)
            if skill in updated["nice_to_have_skills"]:
                updated["nice_to_have_skills"].remove(skill)

    updated["must_have_skills"] = sorted(set(updated["must_have_skills"]))
    updated["nice_to_have_skills"] = sorted(set(updated["nice_to_have_skills"]))
    updated["all_skills"] = sorted(set(updated["must_have_skills"]) | set(updated["nice_to_have_skills"]))
    return updated


def _compute_rank_changes(
    previous: list[dict[str, Any]],
    current: list[dict[str, Any]],
) -> list[str]:
    """Explain exact rank and score movements between previous and refined shortlists."""
    if not previous:
        return []
    prev_ranks = {c["resume_path"]: (idx + 1, c["match_score"], c["candidate_name"]) for idx, c in enumerate(previous)}
    curr_paths = {c["resume_path"] for c in current}

    changes: list[str] = []
    for idx, cand in enumerate(current, start=1):
        path = cand["resume_path"]
        if path not in prev_ranks:
            changes.append(f"- **#{idx} {cand['candidate_name']}**: NEW entry (score {cand['match_score']}/100)")
            continue
        old_rank, old_score, _ = prev_ranks[path]
        delta_rank = old_rank - idx
        delta_score = cand["match_score"] - old_score
        score_tag = f"{delta_score:+d} pts" if delta_score != 0 else "0 pts"
        if delta_rank > 0:
            changes.append(f"- **#{idx} {cand['candidate_name']}**: moved UP {delta_rank} (was #{old_rank}, {score_tag} -> {cand['match_score']}/100)")
        elif delta_rank < 0:
            changes.append(f"- **#{idx} {cand['candidate_name']}**: moved DOWN {abs(delta_rank)} (was #{old_rank}, {score_tag} -> {cand['match_score']}/100)")
        else:
            changes.append(f"- **#{idx} {cand['candidate_name']}**: stayed at #{idx} ({score_tag} -> {cand['match_score']}/100)")

    removed = [f"{name} (was #{rank})" for path, (rank, _, name) in prev_ranks.items() if path not in curr_paths]
    if removed:
        changes.append(f"- **Filtered out** by updated must-have criteria: {', '.join(removed[:6])}")
    return changes


def _analyze_candidate_detail(
    cand: dict[str, Any],
    requirements: dict[str, Any],
    resumes_dir: Path,
) -> dict[str, Any]:
    """Enrich a candidate match with strengths, gaps, degree, and improvement suggestions."""
    resume_path = Path(cand["resume_path"])
    if not resume_path.exists():
        resume_path = resumes_dir / resume_path.name

    all_cand_skills: list[str] = list(cand.get("matched_skills", []))
    degree_level = "Other"
    sections_present: list[str] = []
    if resume_path.exists():
        doc = read_file(str(resume_path))
        if doc.get("success"):
            meta = extract_metadata(doc["content"], cand["resume_path"])
            all_cand_skills = [s.strip() for s in meta["skills"].split(",") if s.strip()]
            degree_level = meta["degree_level"]
            sections_present = list(parse_sections(doc["content"]).keys())

    must_skills = requirements.get("must_have_skills", [])
    nice_skills = requirements.get("nice_to_have_skills", [])
    cand_set = set(all_cand_skills)

    must_hits = [s for s in must_skills if s in cand_set]
    must_gaps = [s for s in must_skills if s not in cand_set]
    nice_hits = [s for s in nice_skills if s in cand_set]
    nice_gaps = [s for s in nice_skills if s not in cand_set]
    all_gaps = list(dict.fromkeys(must_gaps + nice_gaps))

    exp_years = float(cand.get("experience_years", 0.0))
    min_exp = requirements.get("min_experience_years")

    strengths: list[str] = []
    if must_hits:
        strengths.append(f"Matches {len(must_hits)}/{len(must_skills)} must-have skill(s): {', '.join(must_hits[:5])}")
    if nice_hits:
        strengths.append(f"Adds bonus skill(s): {', '.join(nice_hits[:4])}")
    if min_exp and exp_years >= min_exp:
        strengths.append(f"Exceeds experience bar ({exp_years:g} yrs vs {min_exp:g}+ yrs)")
    elif exp_years >= 5:
        strengths.append(f"Senior-level track record ({exp_years:g} years)")
    if degree_level in {"PhD", "Masters"}:
        strengths.append(f"Advanced education ({degree_level})")
    if cand.get("semantic_score", 0) >= 75:
        strengths.append(f"High semantic relevance ({cand['semantic_score']:.1f}/100)")

    suggestions: list[str] = []
    if must_gaps:
        suggestions.append(f"Demonstrate hands-on project or certification experience in: {', '.join(must_gaps[:3])}.")
    if nice_gaps:
        suggestions.append(f"Highlight any exposure to nice-to-have skills ({', '.join(nice_gaps[:3])}) to strengthen fit.")
    if min_exp and exp_years < min_exp:
        suggestions.append(f"Emphasize high-impact ownership and scope to offset {min_exp - exp_years:g} yr experience gap.")
    if "Projects" not in sections_present and cand["match_score"] < 80:
        suggestions.append("Add a concise Projects section with measurable metrics (latency, throughput, or revenue impact).")
    if not suggestions:
        suggestions.append("Profile is strong — prepare deep-dive metrics on system architecture trade-offs for final interviews.")

    enriched = dict(cand)
    enriched.update(
        {
            "all_candidate_skills": all_cand_skills,
            "degree_level": degree_level,
            "must_have_hits": must_hits,
            "nice_to_have_hits": nice_hits,
            "gaps": all_gaps,
            "strengths": strengths or ["Relevant baseline alignment with job description."],
            "improvement_suggestions": suggestions,
            "sections_present": sections_present,
        }
    )
    return enriched


def _assign_decision(score: int, must_gap_count: int) -> tuple[str, str]:
    """Map candidate score & missing must-haves into Round 3 hiring decision."""
    if score >= 82 and must_gap_count == 0:
        return "STRONG HIRE", "High confidence — fast-track to final panel."
    if score >= 70 and must_gap_count == 0:
        return "HIRE", "Solid match across core requirements — advance to technical round."
    if score >= 55 or (score >= 50 and must_gap_count <= 1):
        return "BORDERLINE (Phone Screen)", "Partial fit with clear upside — run focused 30-min screen on gaps."
    return "NO HIRE", "Insufficient overlap with core requirements for this opening."


def _extract_candidate_names_from_query(query: str, shortlist: list[dict[str, Any]]) -> list[str]:
    """Find candidate names mentioned in a natural-language comparison/explanation query."""
    low = query.lower()
    # Check "top N"
    top_match = re.search(r"top\s+(\d+)", low)
    if top_match:
        count = max(2, min(int(top_match.group(1)), len(shortlist)))
        return [c["candidate_name"] for c in shortlist[:count]]

    found: list[str] = []
    for cand in shortlist:
        full_name = cand["candidate_name"]
        first_name = full_name.split()[0].lower()
        if full_name.lower() in low or re.search(rf"\b{re.escape(first_name)}\b", low):
            if full_name not in found:
                found.append(full_name)

    return found


class ProfileMatchingAgent:
    """LangGraph-orchestrated conversational recruiting & multi-round screening agent."""

    def __init__(
        self,
        resumes_dir: str | Path = DEFAULT_RESUMES_DIR,
        chroma_dir: str | Path = DEFAULT_CHROMA_DIR,
        collection_name: str = "agentic_resumes_rag",
        embedder_provider: str = "chroma",
        in_memory: bool = False,
    ) -> None:
        self.resumes_dir = Path(resumes_dir)
        self.chroma_dir = Path(chroma_dir)
        self.collection_name = collection_name
        self.embedder_provider = embedder_provider
        self.in_memory = in_memory

        self.rag, self.matcher = create_rag_search_tool(
            resumes_dir=self.resumes_dir,
            chroma_dir=self.chroma_dir,
            collection_name=self.collection_name,
            embedder_provider=self.embedder_provider,
            in_memory=self.in_memory,
        )
        self.graph = self._build_graph()
        self.state: AgentState = {
            "conversation_history": [],
            "job_description": "",
            "requirements": {},
            "previous_shortlist": [],
            "search_results": [],
            "shortlist": [],
            "rank_changes": [],
            "screening_rounds": {},
            "comparison": {},
            "interview_questions": {},
            "report_markdown": "",
            "reasoning_trace": [],
            "human_feedback": None,
            "refine_from_feedback": False,
            "assistant_response": "",
            "saved_report_path": None,
            "iteration": 0,
        }

    # --- LangGraph Nodes ---

    def _node_parse_jd(self, state: AgentState) -> dict[str, Any]:
        query = state.get("user_query", "").strip()
        has_shortlist = bool(state.get("shortlist"))
        intent = _classify_intent(query, has_shortlist)
        trace = list(state.get("reasoning_trace", []))
        trace.append(f"[Node: parse_jd] intent='{intent}' (shortlist_size={len(state.get('shortlist', []))})")

        updates: dict[str, Any] = {
            "intent": intent,
            "reasoning_trace": trace,
            "refine_from_feedback": False,
        }
        if intent in {"new_search", "multi_round_screen"} and len(query) > 15:
            if not (intent == "multi_round_screen" and state.get("job_description") and len(query) < 60):
                updates["job_description"] = query
        if intent == "refine":
            updates["previous_shortlist"] = list(state.get("shortlist", []))
        return updates

    def _node_extract_requirements(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("reasoning_trace", []))
        intent = state.get("intent", "new_search")
        feedback = state.get("human_feedback")

        if state.get("refine_from_feedback") and feedback:
            reqs = _merge_requirements(state.get("requirements", {}), feedback)
            trace.append(f"[Node: extract_requirements] refined via feedback -> must={reqs['must_have_skills']}, nice={reqs['nice_to_have_skills']}, min_yrs={reqs['min_experience_years']}")
            return {
                "requirements": reqs,
                "previous_shortlist": list(state.get("shortlist", [])),
                "intent": "refine",
                "human_feedback": None,
                "refine_from_feedback": False,
                "reasoning_trace": trace,
            }

        if intent == "refine" and state.get("requirements"):
            reqs = _merge_requirements(state.get("requirements", {}), state.get("user_query", ""))
            trace.append(
                f"[Node: extract_requirements] tool=extract_requirements (merge) -> "
                f"must={reqs['must_have_skills']}, nice={reqs['nice_to_have_skills']}, min_yrs={reqs['min_experience_years']}"
            )
        else:
            jd_text = state.get("job_description") or state.get("user_query", "")
            reqs = extract_requirements(jd_text)
            trace.append(
                f"[Node: extract_requirements] tool=extract_requirements -> role='{reqs['role_title']}', "
                f"must={reqs['must_have_skills']}, nice={reqs['nice_to_have_skills']}, min_yrs={reqs['min_experience_years']}"
            )

        return {"requirements": reqs, "reasoning_trace": trace}

    def _node_search_resumes(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("reasoning_trace", []))
        reqs = state.get("requirements", {})
        jd_text = state.get("job_description") or state.get("user_query", "")
        # Include nice-to-have skills in the semantic query for richer recall
        query_blob = jd_text
        if reqs.get("nice_to_have_skills"):
            query_blob += f"\nNice to have: {', '.join(reqs['nice_to_have_skills'])}"

        top_k = 10
        rag_result = rag_search_resumes(self.matcher, query_blob, requirements=reqs, top_k=top_k)
        matches = rag_result["top_matches"]
        trace.append(
            f"[Node: search_resumes] tool=rag_search_resumes -> retrieved {len(matches)}/{rag_result['total_qualified_candidates']} "
            f"qualified candidates in {rag_result['latency_ms']:.1f} ms"
        )
        return {"search_results": matches, "reasoning_trace": trace}

    def _node_rank_candidates(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("reasoning_trace", []))
        reqs = state.get("requirements", {})
        raw_matches = state.get("search_results", [])
        nice_set = set(reqs.get("nice_to_have_skills", []))

        enriched_list: list[dict[str, Any]] = []
        for cand in raw_matches:
            detail = _analyze_candidate_detail(cand, reqs, self.resumes_dir)
            # Apply modest nice-to-have boost (up to +6 pts)
            if nice_set:
                ratio = len(detail["nice_to_have_hits"]) / len(nice_set)
                boost = int(round(ratio * 6))
                detail["match_score"] = min(100, detail["match_score"] + boost)
            decision, rationale = _assign_decision(detail["match_score"], len([g for g in detail["gaps"] if g in set(reqs.get("must_have_skills", []))]))
            detail["decision"] = decision
            detail["decision_rationale"] = rationale
            enriched_list.append(detail)

        enriched_list.sort(key=lambda c: (c["match_score"], len(c["must_have_hits"]), c["experience_years"]), reverse=True)

        rank_changes: list[str] = []
        if state.get("intent") == "refine" and state.get("previous_shortlist"):
            rank_changes = _compute_rank_changes(state["previous_shortlist"], enriched_list)
            trace.append(f"[Node: rank_candidates] re-ranked {len(enriched_list)} candidates & computed {len(rank_changes)} rank changes")
        else:
            trace.append(f"[Node: rank_candidates] ranked top {len(enriched_list)} candidates with strengths, gaps & suggestions")

        # Populate Part C multi-round screening object when requested
        screening_rounds: dict[str, Any] = dict(state.get("screening_rounds", {}))
        if state.get("intent") == "multi_round_screen":
            total_pool = len(self.rag.list_candidates())
            round_1 = [
                {
                    "rank": i + 1,
                    "candidate_name": c["candidate_name"],
                    "resume_path": c["resume_path"],
                    "match_score": c["match_score"],
                }
                for i, c in enumerate(enriched_list[:10])
            ]
            round_2 = [
                {
                    "candidate_name": c["candidate_name"],
                    "match_score": c["match_score"],
                    "experience_years": c["experience_years"],
                    "degree_level": c["degree_level"],
                    "strengths": c["strengths"],
                    "gaps": c["gaps"],
                    "improvement_suggestions": c["improvement_suggestions"],
                    "sections_present": c["sections_present"],
                }
                for c in enriched_list[:10]
            ]
            round_3 = [
                {
                    "candidate_name": c["candidate_name"],
                    "match_score": c["match_score"],
                    "decision": c["decision"],
                    "rationale": c["decision_rationale"],
                }
                for c in enriched_list[:10]
            ]
            screening_rounds = {
                "total_pool_size": total_pool,
                "round_1_initial_screen": round_1,
                "round_2_deep_analysis": round_2,
                "round_3_final_recommendations": round_3,
            }
            trace.append(
                f"[Node: rank_candidates] multi-round screening complete: "
                f"{total_pool} resumes -> R1({len(round_1)}) -> R2 deep read({len(round_2)}) -> R3 decisions({len(round_3)})"
            )

        return {
            "shortlist": enriched_list,
            "rank_changes": rank_changes,
            "screening_rounds": screening_rounds,
            "reasoning_trace": trace,
        }

    def _node_generate_report(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("reasoning_trace", []))
        intent = state.get("intent", "new_search")
        shortlist = state.get("shortlist", [])
        reqs = state.get("requirements", {})
        query = state.get("user_query", "")

        if intent == "help":
            msg = (
                "Try asking:\n"
                "- \"Find me candidates with React and 3+ years experience\"\n"
                "- \"Now require TypeScript and AWS with 5+ years experience\"\n"
                "- \"Compare the top 3 matches side by side\"\n"
                "- \"Why did John rank higher than Jane?\"\n"
                "- \"Generate interview questions for John Doe\"\n"
                "- \"Run multi-round screening\"\n"
                "- \"Save report to output/match_report.md\""
            )
            trace.append("[Node: generate_report] rendered help message")
            return {"assistant_response": msg, "reasoning_trace": trace}

        if intent in {"compare", "explain_pair"}:
            names = _extract_candidate_names_from_query(query, shortlist)
            if len(names) < 2:
                names = [c["candidate_name"] for c in shortlist[: (3 if intent == "compare" else 2)]]
            comp = compare_candidates(names, shortlist, reqs)
            trace.append(f"[Node: generate_report] tool=compare_candidates({names})")
            if not comp.get("success"):
                return {"assistant_response": comp.get("error", "Could not compare candidates."), "comparison": comp, "reasoning_trace": trace}
            title = "Head-to-Head Explanation" if intent == "explain_pair" else "Side-by-Side Candidate Comparison"
            md = f"### {title}\n\n{comp['markdown_table']}\n\n**Analysis:** {comp['explanation']}"
            if comp["shared_skills"]:
                md += f"\n\n**Shared Skills:** {', '.join(comp['shared_skills'][:10])}"
            return {"assistant_response": md, "comparison": comp, "report_markdown": md, "reasoning_trace": trace}

        if intent == "interview_questions":
            names = _extract_candidate_names_from_query(query, shortlist)
            target = names[0] if names else (shortlist[0]["candidate_name"] if shortlist else "")
            q_data = generate_interview_questions(target, shortlist, reqs, resumes_dir=self.resumes_dir)
            trace.append(f"[Node: generate_report] tool=generate_interview_questions('{target}')")
            if not q_data.get("success"):
                return {"assistant_response": q_data.get("error", "Candidate not found."), "interview_questions": q_data, "reasoning_trace": trace}
            lines = [f"### Screening Interview Questions: {q_data['candidate_name']} (Score: {q_data['match_score']}/100)\n"]
            for cat, qs in q_data["categories"].items():
                lines.append(f"**{cat}**")
                for idx, q in enumerate(qs, start=1):
                    lines.append(f"{idx}. {q}")
                lines.append("")
            md = "\n".join(lines).strip()
            return {"assistant_response": md, "interview_questions": q_data, "report_markdown": md, "reasoning_trace": trace}

        if intent == "save_report":
            path_match = re.search(r"([a-zA-Z0-9_./\\-]+\.(?:md|txt))", query)
            dest = path_match.group(1) if path_match else "output/match_report.md"
            content = state.get("report_markdown") or state.get("assistant_response") or "# Empty Report\n"
            res = write_file(dest, content)
            trace.append(f"[Node: generate_report] tool=write_file('{dest}') -> success={res.get('success')}")
            if res.get("success"):
                msg = f"Saved report to `{res['filepath']}` ({res['bytes_written']} bytes)."
                return {"assistant_response": msg, "saved_report_path": res["filepath"], "reasoning_trace": trace}
            return {"assistant_response": f"Failed to save report: {res.get('error')}", "reasoning_trace": trace}

        min_exp_val = reqs.get("min_experience_years")
        min_exp_label = f"{min_exp_val:g}+ years" if min_exp_val else "Any"
        # Standard search / refine / multi-round screening report
        lines = [
            f"## Match Report: {reqs.get('role_title', 'Target Role')}",
            f"- **Must-Have Skills:** {', '.join(reqs.get('must_have_skills', [])) or 'None specified'}",
            f"- **Nice-to-Have Skills:** {', '.join(reqs.get('nice_to_have_skills', [])) or 'None specified'}",
            f"- **Minimum Experience:** {min_exp_label}",
            f"- **Candidates Shortlisted:** {len(shortlist)}",
            "",
        ]

        if state.get("rank_changes"):
            lines.append("### Ranking Changes After Refinement")
            lines.extend(state["rank_changes"])
            lines.append("")

        if intent == "multi_round_screen" and state.get("screening_rounds"):
            sr = state["screening_rounds"]
            lines.append(f"### Round 1: Initial Screen (Top {len(sr['round_1_initial_screen'])} from {sr['total_pool_size']} Resumes)")
            for r in sr["round_1_initial_screen"]:
                lines.append(f"{r['rank']}. **{r['candidate_name']}** — {r['match_score']}/100 (`{r['resume_path']}`)")
            lines.append("")

            lines.append("### Round 2: Deep Analysis (Strengths, Gaps & Improvement Suggestions)")
            for d in sr["round_2_deep_analysis"][:5]:
                lines.append(f"- **{d['candidate_name']}** ({d['match_score']}/100, {d['experience_years']:g} yrs, {d['degree_level']})")
                lines.append(f"  - *Strengths:* {'; '.join(d['strengths'][:2])}")
                lines.append(f"  - *Gaps:* {', '.join(d['gaps'][:4]) if d['gaps'] else 'None'}")
                lines.append(f"  - *Improvement Suggestion:* {d['improvement_suggestions'][0]}")
            lines.append("")

            lines.append("### Round 3: Final Hire / No-Hire Recommendations")
            lines.append("| Candidate | Score | Recommendation | Rationale |")
            lines.append("| --- | ---: | --- | --- |")
            for rec in sr["round_3_final_recommendations"]:
                lines.append(f"| {rec['candidate_name']} | {rec['match_score']} | **{rec['decision']}** | {rec['rationale']} |")
            lines.append("")
        elif not shortlist:
            lines.append("No candidates matched all must-have requirements. Try relaxing a skill or lowering minimum years of experience.")
        else:
            lines.append("### Top Ranked Candidates")
            for idx, c in enumerate(shortlist[:5], start=1):
                lines.append(f"{idx}. **{c['candidate_name']}** — **{c['match_score']}/100** | `{c['resume_path']}` | {c['experience_years']:g} yrs | **{c['decision']}**")
                lines.append(f"   - *Strengths:* {'; '.join(c['strengths'][:2])}")
                lines.append(f"   - *Gaps:* {', '.join(c['gaps'][:4]) if c['gaps'] else 'None'}")
                if c["decision"].startswith("BORDERLINE") or c["gaps"]:
                    lines.append(f"   - *Improvement Tip:* {c['improvement_suggestions'][0]}")

        md = "\n".join(lines).strip()
        trace.append(f"[Node: generate_report] generated explainable Markdown report ({len(md)} chars)")
        return {"assistant_response": md, "report_markdown": md, "reasoning_trace": trace}

    def _node_human_feedback_loop(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("reasoning_trace", []))
        feedback = state.get("human_feedback")
        if feedback and feedback.strip():
            trace.append(f"[Node: human_feedback_loop] received feedback='{feedback.strip()}' -> looping to extract_requirements")
            return {"refine_from_feedback": True, "reasoning_trace": trace}
        trace.append("[Node: human_feedback_loop] ready for next user turn -> END")
        return {"refine_from_feedback": False, "reasoning_trace": trace}

    # --- Conditional Edges ---

    def _route_after_parse(self, state: AgentState) -> Literal["extract_requirements", "generate_report"]:
        intent = state.get("intent", "new_search")
        if intent in {"new_search", "refine", "multi_round_screen"}:
            return "extract_requirements"
        return "generate_report"

    def _route_after_feedback(self, state: AgentState) -> Literal["extract_requirements", "__end__"]:
        if state.get("refine_from_feedback"):
            return "extract_requirements"
        return END

    def _build_graph(self) -> Any:
        workflow = StateGraph(AgentState)
        workflow.add_node("parse_jd", self._node_parse_jd)
        workflow.add_node("extract_requirements", self._node_extract_requirements)
        workflow.add_node("search_resumes", self._node_search_resumes)
        workflow.add_node("rank_candidates", self._node_rank_candidates)
        workflow.add_node("generate_report", self._node_generate_report)
        workflow.add_node("human_feedback_loop", self._node_human_feedback_loop)

        workflow.add_edge(START, "parse_jd")
        workflow.add_conditional_edges(
            "parse_jd",
            self._route_after_parse,
            {
                "extract_requirements": "extract_requirements",
                "generate_report": "generate_report",
            },
        )
        workflow.add_edge("extract_requirements", "search_resumes")
        workflow.add_edge("search_resumes", "rank_candidates")
        workflow.add_edge("rank_candidates", "generate_report")
        workflow.add_edge("generate_report", "human_feedback_loop")
        workflow.add_conditional_edges(
            "human_feedback_loop",
            self._route_after_feedback,
            {
                "extract_requirements": "extract_requirements",
                END: END,
            },
        )
        return workflow.compile()

    def ask(self, user_query: str, human_feedback: str | None = None) -> dict[str, Any]:
        """Run one full turn through the compiled LangGraph workflow."""
        self.state["user_query"] = user_query
        self.state["reasoning_trace"] = []
        self.state["human_feedback"] = human_feedback
        self.state["refine_from_feedback"] = False
        self.state["iteration"] = int(self.state.get("iteration", 0)) + 1

        history = list(self.state.get("conversation_history", []))
        history.append({"role": "user", "content": user_query})
        self.state["conversation_history"] = history

        result_state = self.graph.invoke(self.state)
        self.state = dict(result_state)

        history = list(self.state.get("conversation_history", []))
        history.append({"role": "assistant", "content": self.state.get("assistant_response", "")})
        self.state["conversation_history"] = history

        return {
            "response": self.state.get("assistant_response", ""),
            "intent": self.state.get("intent", ""),
            "trace": self.state.get("reasoning_trace", []),
            "shortlist": self.state.get("shortlist", []),
            "rank_changes": self.state.get("rank_changes", []),
            "requirements": self.state.get("requirements", {}),
            "screening_rounds": self.state.get("screening_rounds", {}),
        }

    def get_mermaid_diagram(self) -> str:
        """Export the compiled LangGraph structure as Mermaid syntax."""
        return self.graph.get_graph().draw_mermaid()

    def reset(self) -> None:
        """Clear conversational state while keeping the indexed ChromaDB vector store."""
        self.state = {
            "conversation_history": [],
            "job_description": "",
            "requirements": {},
            "previous_shortlist": [],
            "search_results": [],
            "shortlist": [],
            "rank_changes": [],
            "screening_rounds": {},
            "comparison": {},
            "interview_questions": {},
            "report_markdown": "",
            "reasoning_trace": [],
            "human_feedback": None,
            "refine_from_feedback": False,
            "assistant_response": "",
            "saved_report_path": None,
            "iteration": 0,
        }


if __name__ == "__main__":
    agent = ProfileMatchingAgent()
    print("=== Compiled LangGraph Mermaid Diagram ===")
    print(agent.get_mermaid_diagram())
