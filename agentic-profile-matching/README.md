# Agentic Profile Matching (LangGraph)

An autonomous, conversational **LangGraph** profile-matching agent that orchestrates **Milestone 1 file system tools** (`fs_tools.py`), **Milestone 2 ChromaDB hybrid RAG search** (`rag-profile-matching`), and three new agentic tools for requirement parsing, side-by-side comparison, interview question generation, iterative refinement, and **3-round screening across 100 resumes**.

## State Machine Diagram

![LangGraph State Machine Diagram](state_machine_diagram.png)

```mermaid
flowchart LR
    START([START]) --> parse_jd["parse_jd\n(Intent & Routing)"]
    parse_jd -->|"new_search / refine /\nmulti_round_screen"| extract_requirements["extract_requirements\n(must-have vs nice-to-have)"]
    extract_requirements --> search_resumes["search_resumes\n(M2 ChromaDB Hybrid RAG)"]
    search_resumes --> rank_candidates["rank_candidates\n(Score, Diff & 3-Round Screen)"]
    rank_candidates --> generate_report["generate_report\n(Compare, Qs & Markdown)"]
    parse_jd -->|"compare / explain /\ninterview Qs / save"| generate_report
    generate_report --> human_feedback_loop["human_feedback_loop\n(Approve or Refine)"]
    human_feedback_loop -->|"feedback triggers\nrefinement"| extract_requirements
    human_feedback_loop --> END([END])
```

## Project Structure

```text
agentic-profile-matching/
├── matching_agent.py            # Part A+B+C: LangGraph StateGraph, AgentState & multi-round screening
├── agent_tools.py               # M1 fs_tools + M2 RAG tool + extract/compare/interview tools
├── chat_cli.py                  # Interactive conversational CLI with live reasoning trace
├── scenarios.py                 # 6 end-to-end test conversation flows -> output/scenarios_report.md
├── generate_diagram.py          # Renders state_machine_diagram.png
├── state_machine_diagram.png    # Visual LangGraph state machine diagram
├── demo.py                      # Auto-paced 5-6 minute video demo runner (hides .env)
├── scripts/
│   └── generate_100_resumes.py  # Builds 100-resume corpus (32 M2 + 68 synthetic) for Part C
├── output/                      # Generated scenarios report & multi-round screening report
├── tests/
│   └── test_matching_agent.py   # Automated pytest suite
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Assignment Coverage

- **Part A — Agent Architecture:** `TypedDict` `AgentState` tracking conversation history, requirements, shortlist, previous shortlist, screening rounds, and reasoning trace inside a compiled **LangGraph `StateGraph`** with conditional routing and a human feedback loop.
- **Tools Available to Agent:**
  - **Milestone 1:** `read_file`, `list_files`, `write_file`, `search_in_file`
  - **Milestone 2:** `rag_search_resumes` (ChromaDB `all-MiniLM-L6-v2` hybrid search)
  - **New Milestone 3 Tools:** `extract_requirements(jd)`, `compare_candidates(candidate_ids)`, `generate_interview_questions(candidate_id)`
- **Part B — Interactive Features:** Natural-language CLI supporting queries like *"Find me candidates with React and 3+ years experience"*, *"Compare the top 3 matches side by side"*, *"Why did John rank higher than Jane?"*, and iterative refinement that **re-ranks and explains exact rank/score changes**.
- **Part C — Advanced Capabilities:**
  - **Multi-Round Screening:** **Round 1** screens **100 resumes → Top 10**, **Round 2** performs deep full-resume analysis (strengths, gaps, improvement tips), and **Round 3** outputs explicit **`STRONG HIRE` / `HIRE` / `BORDERLINE` / `NO HIRE`** recommendations.
  - **Explainability:** Detailed Markdown reports with section evidence, skill gaps, and actionable improvement suggestions for borderline candidates.

## Setup & Usage

```powershell
cd agentic-profile-matching
pip install -r requirements.txt

# 1. Generate 100-resume pool for Part C multi-round screening
python scripts/generate_100_resumes.py

# 2. Launch interactive conversational CLI
python chat_cli.py
# Or run against the 100-resume corpus:
python chat_cli.py --use-100-resumes

# 3. Run all 6 automated conversation scenarios
python scenarios.py

# 4. Run automated pytest suite
pytest -v

# 5. Run the record-ready 5-6 minute demo
python demo.py
```

## 5–6 Minute Demo Video Outline

1. Open a standalone PowerShell window inside `agentic-profile-matching/` and press **`Win + Shift + R`** selecting **only** that terminal (keeps chat/desktop hidden).
2. Run `python demo.py` — it clears the screen and walks automatically through:
   - **Step 1/6:** Architecture & LangGraph workflow overview
   - **Step 2/6:** `pytest -v` test suite
   - **Step 3/6:** Natural-language React search + side-by-side comparison
   - **Step 4/6:** Python Backend search → iterative refinement (`Kubernetes` & `6+ yrs`) with rank-change diff → *"Why did John rank higher than Ananya?"*
   - **Step 5/6:** Tailored interview questions + saving Markdown report via Milestone 1 `write_file`
   - **Step 6/6:** **Multi-round screening across 100 resumes → Top 10 → Deep Analysis → Final Hire / No-Hire decisions**
3. Optionally show `state_machine_diagram.png` and `output/scenarios_report.md` briefly at the end.

## Submission Checklist
- [x] `matching_agent.py` with compiled LangGraph `StateGraph` & feedback loop
- [x] Visual state machine diagram (`state_machine_diagram.png` + Mermaid)
- [x] All M1, M2, and 3 new agent tools in `agent_tools.py`
- [x] Interactive CLI chat interface (`chat_cli.py`)
- [x] 6 test conversation scenarios (`scenarios.py` → `output/scenarios_report.md`)
- [x] Multi-round screening across 100 resumes + explainable reports
- [x] Automated `pytest` suite (`tests/test_matching_agent.py`)
- [ ] Record 5–6 minute demo video & submit links

