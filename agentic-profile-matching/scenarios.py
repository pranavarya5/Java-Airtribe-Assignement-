"""Run 6 end-to-end test conversation flows demonstrating every Part A, B, and C feature.

Saves a full Markdown transcript to ``output/scenarios_report.md``.

Usage:
    python scenarios.py
"""

from __future__ import annotations

from pathlib import Path

from agent_tools import PROJECT_DIR, write_file
from matching_agent import ProfileMatchingAgent
from scripts.generate_100_resumes import OUT_DIR as RESUMES_100_DIR, generate_100


def run_all_scenarios(use_100_for_screening: bool = True) -> list[dict[str, object]]:
    agent = ProfileMatchingAgent(in_memory=True, collection_name="scenarios_m2")
    results: list[dict[str, object]] = []
    report_blocks: list[str] = ["# Agentic Profile Matching — Test Conversation Scenarios\n"]

    flows = [
        (
            "Scenario 1: Natural Language Search & Side-by-Side Comparison",
            [
                "Find me candidates with React and 3+ years experience",
                "Compare the top 3 matches side by side",
            ],
        ),
        (
            "Scenario 2: Iterative Refinement & Rank-Change Explanation",
            [
                "Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, PostgreSQL, Docker, AWS. Nice to have: Redis, Kafka.",
                "Now require Kubernetes and 6+ years experience",
            ],
        ),
        (
            "Scenario 3: Pairwise Explanation ('Why did X rank higher than Y?')",
            [
                "Looking for a Senior Machine Learning Scientist with 4+ years experience in Python, PyTorch, Machine Learning, and NLP.",
                "Why did Jane rank higher than Rohan?",
            ],
        ),
        (
            "Scenario 4: Interview Questions & Save Explainable Report",
            [
                "Lead DevOps Engineer with 5+ years experience in Kubernetes, Terraform, AWS, Docker, CI/CD.",
                "Generate interview questions for the top candidate",
                "Save report to output/devops_match_report.md",
            ],
        ),
        (
            "Scenario 5: Borderline Candidate Improvement Tips & Nice-to-Have Refinement",
            [
                "Java Backend Engineer with 3+ years experience in Java, Spring Boot, Kafka.",
                "Prefer candidates with Kubernetes and Redis as nice to have",
            ],
        ),
    ]

    for title, turns in flows:
        agent.reset()
        report_blocks.append(f"## {title}\n")
        flow_record = {"title": title, "turns": []}
        for q in turns:
            out = agent.ask(q)
            report_blocks.append(f"**User:** {q}\n")
            report_blocks.append("**Trace:**\n" + "\n".join(f"- `{t}`" for t in out["trace"]) + "\n")
            report_blocks.append(f"{out['response']}\n\n---\n")
            flow_record["turns"].append({"query": q, "intent": out["intent"], "shortlist_size": len(out["shortlist"])})
        results.append(flow_record)

    # Scenario 6: Part C Multi-Round Screening across 100 Resumes
    if use_100_for_screening:
        if not RESUMES_100_DIR.exists() or len(list(RESUMES_100_DIR.iterdir())) < 100:
            generate_100(RESUMES_100_DIR)
        agent_100 = ProfileMatchingAgent(
            resumes_dir=RESUMES_100_DIR,
            chroma_dir=PROJECT_DIR / "chroma_db_100",
            collection_name="scenarios_100_pool",
        )
        title = "Scenario 6: Multi-Round Screening (100 Resumes -> Top 10 -> Deep Analysis -> Final Hire/No-Hire)"
        q = (
            "Run multi-round screening on 100 resumes for a Senior Python Backend Engineer "
            "requiring 5+ years Python, FastAPI, PostgreSQL, Docker. Nice to have: AWS, Redis, Kubernetes."
        )
        out = agent_100.ask(q)
        report_blocks.append(f"## {title}\n")
        report_blocks.append(f"**User:** {q}\n")
        report_blocks.append("**Trace:**\n" + "\n".join(f"- `{t}`" for t in out["trace"]) + "\n")
        report_blocks.append(f"{out['response']}\n")
        results.append(
            {
                "title": title,
                "turns": [
                    {
                        "query": q,
                        "intent": out["intent"],
                        "pool_size": out["screening_rounds"].get("total_pool_size", 0),
                        "shortlist_size": len(out["shortlist"]),
                    }
                ],
            }
        )
        write_file(str(PROJECT_DIR / "output" / "multi_round_screening_report.md"), out["response"])

    write_file(str(PROJECT_DIR / "output" / "scenarios_report.md"), "\n".join(report_blocks))
    return results


if __name__ == "__main__":
    summary = run_all_scenarios()
    print(f"Completed {len(summary)} conversation scenarios:")
    for item in summary:
        print(f"  - {item['title']} ({len(item['turns'])} turn(s))")
    print("Saved report: output/scenarios_report.md")
