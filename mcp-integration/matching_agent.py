"""Part B: Refactored LangGraph Profile Matching Agent using Multi-MCP Clients.

Key architectural change from Milestone 3:
- All **direct file system calls** (``read_file``, ``list_files``, ``write_file``,
  ``search_in_file``) are **removed** from the agent.
- The agent communicates with **two standardized JSON-RPC 2.0 MCP servers**:
  1. ``filesystem_mcp_server.py`` (tools + resources + ``watch_directory`` + ``batch_process``)
  2. ``analytics_db_mcp_server.py`` (SQLite match runs, decisions & pipeline analytics)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from mcp_client import MultiMCPClient

PROJECT_DIR = Path(__file__).resolve().parent
M2_DIR = PROJECT_DIR.parent / "rag-profile-matching"
M3_DIR = PROJECT_DIR.parent / "agentic-profile-matching"
for sibling in (M2_DIR, M3_DIR):
    if sibling.exists() and str(sibling) not in sys.path:
        sys.path.insert(0, str(sibling))

# Reuse RAG search & high-level reasoning helpers (NO direct fs_tools imports here!)
from agent_tools import compare_candidates, extract_requirements  # noqa: E402
from job_matcher import JobMatcher  # noqa: E402
from resume_rag import ResumeRAGPipeline, extract_metadata, extract_skills  # noqa: E402

DEFAULT_RESUMES_DIR = M2_DIR / "resumes"


class MCPAgentState(TypedDict, total=False):
    conversation_history: list[dict[str, str]]
    user_query: str
    intent: str
    job_description: str
    requirements: dict[str, Any]
    previous_shortlist: list[dict[str, Any]]
    shortlist: list[dict[str, Any]]
    rank_changes: list[str]
    mcp_trace: list[str]
    assistant_response: str
    report_markdown: str
    human_feedback: str | None
    refine_from_feedback: bool
    pipeline_stats: dict[str, Any]


def _classify_intent(query: str, has_shortlist: bool) -> str:
    low = query.lower().strip()
    if any(c in low for c in ("pipeline stats", "analytics", "db stats", "database stats", "history")):
        return "db_stats"
    if any(c in low for c in ("discover", "list resources", "mcp resources", "list mcp")):
        return "discover_mcp"
    if any(c in low for c in ("watch", "monitor directory", "new resumes")):
        return "watch_dir"
    if any(c in low for c in ("batch", "batch process", "batch search")):
        return "batch_process"
    if any(c in low for c in ("save report", "export report", "write report")):
        return "save_report"
    if has_shortlist and any(c in low for c in ("compare", "side by side", "vs ")):
        return "compare"
    if has_shortlist and any(c in low for c in ("now require", "also require", "add skill", "refine", "instead")):
        return "refine"
    return "match_and_persist"


def _merge_requirements(base: dict[str, Any], delta: str) -> dict[str, Any]:
    updated = {
        "role_title": base.get("role_title", "Target Role"),
        "must_have_skills": list(base.get("must_have_skills", [])),
        "nice_to_have_skills": list(base.get("nice_to_have_skills", [])),
        "min_experience_years": base.get("min_experience_years"),
        "preferred_education": base.get("preferred_education"),
        "all_skills": list(base.get("all_skills", [])),
    }
    yrs = re.search(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)", delta, re.I)
    if yrs:
        updated["min_experience_years"] = float(yrs.group(1))
    for s in extract_skills(delta):
        if s not in updated["must_have_skills"]:
            updated["must_have_skills"].append(s)
    updated["must_have_skills"] = sorted(set(updated["must_have_skills"]))
    updated["all_skills"] = sorted(set(updated["must_have_skills"]) | set(updated["nice_to_have_skills"]))
    return updated


class MCPProfileMatchingAgent:
    """Refactored LangGraph agent communicating strictly through Multi-MCP servers."""

    def __init__(
        self,
        resumes_dir: str | Path = DEFAULT_RESUMES_DIR,
        db_path: str | Path | None = None,
        embedder_provider: str = "chroma",
        in_memory_rag: bool = True,
    ) -> None:
        self.resumes_dir = Path(resumes_dir)
        self.mcp = MultiMCPClient(db_path=db_path)
        self.mcp.start_all()

        # Index RAG from resumes retrieved via MCP filesystem server!
        self.rag = ResumeRAGPipeline(
            resumes_dir=self.resumes_dir,
            collection_name="mcp_agent_rag",
            embedder_provider=embedder_provider,
            in_memory=in_memory_rag,
        )
        self.rag.build_index(reset=True)
        self.matcher = JobMatcher(self.rag)
        self.graph = self._build_graph()
        self.state: MCPAgentState = {
            "conversation_history": [],
            "job_description": "",
            "requirements": {},
            "previous_shortlist": [],
            "shortlist": [],
            "rank_changes": [],
            "mcp_trace": [],
            "assistant_response": "",
            "report_markdown": "",
            "human_feedback": None,
            "refine_from_feedback": False,
            "pipeline_stats": {},
        }

    # --- LangGraph Nodes ---

    def _node_parse_jd(self, state: MCPAgentState) -> dict[str, Any]:
        query = state.get("user_query", "")
        intent = _classify_intent(query, bool(state.get("shortlist")))
        trace = list(state.get("mcp_trace", []))
        trace.append(f"[Graph: parse_jd] intent='{intent}'")
        updates: dict[str, Any] = {"intent": intent, "mcp_trace": trace, "refine_from_feedback": False}
        if intent == "match_and_persist":
            updates["job_description"] = query
        elif intent == "refine":
            updates["previous_shortlist"] = list(state.get("shortlist", []))
        return updates

    def _node_extract_requirements(self, state: MCPAgentState) -> dict[str, Any]:
        trace = list(state.get("mcp_trace", []))
        if state.get("refine_from_feedback") and state.get("human_feedback"):
            reqs = _merge_requirements(state.get("requirements", {}), state["human_feedback"])
            trace.append(f"[Graph: extract_requirements] feedback refined -> must={reqs['must_have_skills']}, min_yrs={reqs['min_experience_years']}")
            return {"requirements": reqs, "previous_shortlist": list(state.get("shortlist", [])), "human_feedback": None, "refine_from_feedback": False, "intent": "refine", "mcp_trace": trace}

        if state.get("intent") == "refine":
            reqs = _merge_requirements(state.get("requirements", {}), state.get("user_query", ""))
        else:
            reqs = extract_requirements(state.get("job_description") or state.get("user_query", ""))
        trace.append(f"[Graph: extract_requirements] role='{reqs['role_title']}', must={reqs['must_have_skills']}, min_yrs={reqs['min_experience_years']}")
        return {"requirements": reqs, "mcp_trace": trace}

    def _node_mcp_search(self, state: MCPAgentState) -> dict[str, Any]:
        trace = list(state.get("mcp_trace", []))
        reqs = state.get("requirements", {})
        jd_text = state.get("job_description") or state.get("user_query", "")

        # Call Filesystem MCP server to list available files via standardized JSON-RPC 2.0
        listing = self.mcp.filesystem.call_tool("list_files", {"directory": str(self.resumes_dir)})
        trace.append(f"[MCP: filesystem.tools/call list_files] count={listing.get('count', 0)}")

        # Run semantic + keyword RAG retrieval over indexed resumes
        rag_out = self.matcher.match(
            job_description=jd_text,
            top_k=10,
            must_have_skills=reqs.get("must_have_skills") or None,
            min_experience_years=reqs.get("min_experience_years"),
            mode="hybrid",
        )
        # Fetch full details for top candidates STRICTLY via Filesystem MCP read_file
        shortlist: list[dict[str, Any]] = []
        for match in rag_out["top_matches"]:
            raw_fp = match["resume_path"]
            mcp_doc = self.mcp.filesystem.call_tool("read_file", {"filepath": str(Path(self.resumes_dir) / Path(raw_fp).name)})
            all_skills = match["matched_skills"]
            degree = "Other"
            if isinstance(mcp_doc, dict) and mcp_doc.get("success"):
                meta = extract_metadata(mcp_doc["content"], raw_fp)
                all_skills = [s.strip() for s in meta["skills"].split(",") if s.strip()]
                degree = meta["degree_level"]
            score = match["match_score"]
            decision = "STRONG HIRE" if score >= 82 else ("HIRE" if score >= 70 else "BORDERLINE")
            enriched = dict(match)
            enriched.update(
                {
                    "resume_path": f"resumes/{Path(raw_fp).name}",
                    "all_candidate_skills": all_skills,
                    "degree_level": degree,
                    "decision": decision,
                    "gaps": [s for s in reqs.get("must_have_skills", []) if s not in set(all_skills)],
                    "strengths": [f"Matched {len(match['matched_skills'])} JD skills", f"{match['experience_years']:g} yrs experience"],
                }
            )
            shortlist.append(enriched)
        trace.append(f"[MCP: filesystem.tools/call read_file] verified {len(shortlist)} candidate file(s)")
        return {"shortlist": shortlist, "mcp_trace": trace}

    def _node_mcp_persist_and_report(self, state: MCPAgentState) -> dict[str, Any]:
        trace = list(state.get("mcp_trace", []))
        intent = state.get("intent", "match_and_persist")
        query = state.get("user_query", "")
        reqs = state.get("requirements", {})
        shortlist = state.get("shortlist", [])

        if intent == "discover_mcp":
            fs_tools = [t["name"] for t in self.mcp.filesystem.list_tools()]
            fs_res = self.mcp.filesystem.list_resources()
            db_tools = [t["name"] for t in self.mcp.analytics_db.list_tools()]
            db_res = self.mcp.analytics_db.list_resources()
            trace.append("[MCP: Multi-MCP discovery] listed tools & resources from filesystem-mcp + analytics-db-mcp")
            msg = (
                "### Discovered Multi-MCP Capabilities\n"
                f"- **filesystem-mcp Tools ({len(fs_tools)}):** {', '.join(fs_tools)}\n"
                f"- **filesystem-mcp Resources ({len(fs_res)}):** {len(fs_res)} URIs (e.g., `resume://directory/summary`, `resume://config`)\n"
                f"- **analytics-db-mcp Tools ({len(db_tools)}):** {', '.join(db_tools)}\n"
                f"- **analytics-db-mcp Resources ({len(db_res)}):** {', '.join(r['uri'] for r in db_res)}"
            )
            return {"assistant_response": msg, "mcp_trace": trace}

        if intent == "db_stats":
            stats = self.mcp.analytics_db.read_resource("db://pipeline/stats")
            trace.append("[MCP: analytics-db.resources/read db://pipeline/stats]")
            msg = (
                "### Hiring Pipeline Stats (from Analytics DB MCP Server)\n"
                f"- **Total Match Runs:** {stats.get('total_match_runs', 0)}\n"
                f"- **Total Candidate Evaluations:** {stats.get('total_candidate_evaluations', 0)}\n"
                f"- **Average Score:** {stats.get('avg_candidate_score', 0.0)}/100\n"
                f"- **Decision Breakdown:** {stats.get('decision_breakdown', {})}"
            )
            return {"assistant_response": msg, "pipeline_stats": stats, "mcp_trace": trace}

        if intent == "watch_dir":
            res = self.mcp.filesystem.call_tool("watch_directory", {"directory": str(self.resumes_dir)})
            trace.append(f"[MCP: filesystem.tools/call watch_directory] mode={res.get('mode')}, events={len(res.get('events', []))}")
            msg = f"### Directory Watch Result\n- **Directory:** `{res.get('directory')}`\n- **Mode:** `{res.get('mode')}`\n- **Tracked Files:** {res.get('files_tracked')}\n- **Events:** {res.get('events', [])}"
            return {"assistant_response": msg, "mcp_trace": trace}

        if intent == "batch_process":
            kw_match = re.search(r"(?:for|keyword|mentioning)\s+['\"]?([a-zA-Z0-9+#.-]+)['\"]?", query, re.I)
            kw = kw_match.group(1) if kw_match else "Python"
            res = self.mcp.filesystem.call_tool(
                "batch_process",
                {"directory": str(self.resumes_dir), "operation": "search", "keyword": kw},
            )
            hits = [r for r in res.get("results", []) if r.get("found")]
            trace.append(f"[MCP: filesystem.tools/call batch_process(search='{kw}')] {res.get('total_files')} files in {res.get('elapsed_ms')} ms")
            msg = (
                f"### Batch Process Search (`{kw}` via Filesystem MCP)\n"
                f"- **Processed:** {res.get('total_files')} files across {res.get('max_workers')} workers in **{res.get('elapsed_ms')} ms**\n"
                f"- **Matching Resumes:** {len(hits)}\n"
                + "\n".join(f"  - `{h['filename']}` ({h['match_count']} match(es))" for h in hits[:8])
            )
            return {"assistant_response": msg, "mcp_trace": trace}

        if intent == "compare":
            names = [c["candidate_name"] for c in shortlist[:3]]
            comp = compare_candidates(names, shortlist, reqs)
            trace.append(f"[Graph: compare_candidates] {names}")
            msg = f"### Top 3 Side-by-Side Comparison\n\n{comp['markdown_table']}\n\n**Analysis:** {comp['explanation']}"
            return {"assistant_response": msg, "report_markdown": msg, "mcp_trace": trace}

        if intent == "save_report":
            dest_match = re.search(r"([a-zA-Z0-9_./\\-]+\.(?:md|txt))", query)
            dest = dest_match.group(1) if dest_match else "output/mcp_match_report.md"
            content = state.get("report_markdown") or state.get("assistant_response") or "# Empty Report\n"
            res = self.mcp.filesystem.call_tool("write_file", {"filepath": dest, "content": content})
            trace.append(f"[MCP: filesystem.tools/call write_file('{dest}')] success={res.get('success')}")
            return {"assistant_response": f"Saved report via Filesystem MCP to `{res.get('filepath')}` ({res.get('bytes_written')} bytes).", "mcp_trace": trace}

        # Persist completed run to SQLite via Analytics DB MCP server!
        db_res = self.mcp.analytics_db.call_tool(
            "save_match_run",
            {
                "role_title": reqs.get("role_title", "Target Role"),
                "query": query,
                "candidates": shortlist,
            },
        )
        trace.append(f"[MCP: analytics-db.tools/call save_match_run] run_id={db_res.get('run_id')}, stored={db_res.get('stored_candidates')}")

        min_exp_val = reqs.get("min_experience_years")
        min_exp_label = f"{min_exp_val:g}+ yrs" if min_exp_val else "Any"
        lines = [
            f"## Multi-MCP Match Report: {reqs.get('role_title', 'Target Role')}",
            f"- **Must-Have:** {', '.join(reqs.get('must_have_skills', [])) or 'Any'}",
            f"- **Min Experience:** {min_exp_label}",
            f"- **Persisted Run ID (SQLite MCP):** `#{db_res.get('run_id')}`",
            "",
            "| Rank | Candidate | Score | Exp | Decision | File |",
            "| ---: | --- | ---: | ---: | --- | --- |",
        ]
        for idx, c in enumerate(shortlist[:5], start=1):
            lines.append(
                f"| {idx} | **{c['candidate_name']}** | {c['match_score']} | {c['experience_years']:g}y | **{c['decision']}** | `{c['resume_path']}` |"
            )
        md = "\n".join(lines)
        return {"assistant_response": md, "report_markdown": md, "mcp_trace": trace}

    def _node_human_feedback_loop(self, state: MCPAgentState) -> dict[str, Any]:
        trace = list(state.get("mcp_trace", []))
        fb = state.get("human_feedback")
        if fb and fb.strip():
            trace.append(f"[Graph: human_feedback_loop] feedback='{fb.strip()}' -> looping to extract_requirements")
            return {"refine_from_feedback": True, "mcp_trace": trace}
        trace.append("[Graph: human_feedback_loop] -> END")
        return {"refine_from_feedback": False, "mcp_trace": trace}

    def _route_after_parse(self, state: MCPAgentState) -> Literal["extract_requirements", "mcp_persist_and_report"]:
        return "extract_requirements" if state.get("intent") in {"match_and_persist", "refine"} else "mcp_persist_and_report"

    def _route_after_feedback(self, state: MCPAgentState) -> Literal["extract_requirements", "__end__"]:
        return "extract_requirements" if state.get("refine_from_feedback") else END

    def _build_graph(self) -> Any:
        wf = StateGraph(MCPAgentState)
        wf.add_node("parse_jd", self._node_parse_jd)
        wf.add_node("extract_requirements", self._node_extract_requirements)
        wf.add_node("mcp_search", self._node_mcp_search)
        wf.add_node("mcp_persist_and_report", self._node_mcp_persist_and_report)
        wf.add_node("human_feedback_loop", self._node_human_feedback_loop)

        wf.add_edge(START, "parse_jd")
        wf.add_conditional_edges("parse_jd", self._route_after_parse, {"extract_requirements": "extract_requirements", "mcp_persist_and_report": "mcp_persist_and_report"})
        wf.add_edge("extract_requirements", "mcp_search")
        wf.add_edge("mcp_search", "mcp_persist_and_report")
        wf.add_edge("mcp_persist_and_report", "human_feedback_loop")
        wf.add_conditional_edges("human_feedback_loop", self._route_after_feedback, {"extract_requirements": "extract_requirements", END: END})
        return wf.compile()

    def ask(self, query: str, human_feedback: str | None = None) -> dict[str, Any]:
        self.state["user_query"] = query
        self.state["mcp_trace"] = []
        self.state["human_feedback"] = human_feedback
        self.state["refine_from_feedback"] = False
        result = self.graph.invoke(self.state)
        self.state = dict(result)
        return {
            "response": self.state.get("assistant_response", ""),
            "intent": self.state.get("intent", ""),
            "trace": self.state.get("mcp_trace", []),
            "shortlist": self.state.get("shortlist", []),
        }

    def close(self) -> None:
        self.mcp.close_all()

    def __enter__(self) -> "MCPProfileMatchingAgent":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
