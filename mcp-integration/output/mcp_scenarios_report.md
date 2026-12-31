# Milestone 4: MCP Integration — Test Scenarios Report

## Scenario 1: JSON-RPC 2.0 Discovery & Error Handling
- **filesystem-mcp tools:** `['read_file', 'list_files', 'write_file', 'search_in_file', 'watch_directory', 'batch_process']`
- **filesystem-mcp resources:** 34 URIs (sample: `['resume://directory/summary', 'resume://config', 'resume://files/resume_aditya_verma.pdf', 'resume://files/resume_aisha_rahman.docx']`)
- **analytics-db-mcp tools:** `['save_match_run', 'record_decision', 'get_top_candidates', 'get_pipeline_stats']`
- **analytics-db-mcp resources:** `['db://pipeline/stats', 'db://runs/recent']`
- **Unknown method error code:** `-32601` (Method not found: nonexistent/method)
- **Missing resource error code:** `-32002` (Resource not found: resume://files/missing.pdf)

## Scenario 2: `watch_directory()` Live Change Detection
- **Baseline:** mode=`baseline_registered`, tracked=0
- **After create:** `[{'event': 'created', 'file': 'resume_new_candidate.txt', 'size_bytes': 51, 'filepath': 'C:\\Users\\aryap\\AppData\\Local\\Temp\\tmpkmq4szmm\\resume_new_candidate.txt'}]`
- **After modify:** `[{'event': 'modified', 'file': 'resume_new_candidate.txt', 'size_bytes': 58, 'filepath': 'C:\\Users\\aryap\\AppData\\Local\\Temp\\tmpkmq4szmm\\resume_new_candidate.txt'}]`

## Scenario 3: `batch_process()` Parallel Keyword Search
- **Files Processed:** 32 in **427.98 ms** (6 workers)
- **Kubernetes Matches:** 13 resumes
  - `resume_ananya_sharma.docx` (2 match(es))
  - `resume_claire_dubois.docx` (3 match(es))
  - `resume_daniel_park.docx` (3 match(es))
  - `resume_david_kim.txt` (1 match(es))
  - `resume_fatima_al_mansoor.pdf` (3 match(es))
  - `resume_giulia_ferrari.docx` (1 match(es))

## Scenario 4: Multi-MCP Discovery via Agent
### Discovered Multi-MCP Capabilities
- **filesystem-mcp Tools (6):** read_file, list_files, write_file, search_in_file, watch_directory, batch_process
- **filesystem-mcp Resources (34):** 34 URIs (e.g., `resume://directory/summary`, `resume://config`)
- **analytics-db-mcp Tools (4):** save_match_run, record_decision, get_top_candidates, get_pipeline_stats
- **analytics-db-mcp Resources (2):** db://pipeline/stats, db://runs/recent

## Scenario 5: LangGraph Match -> Compare -> MCP Save Report
## Multi-MCP Match Report: Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, Post
- **Must-Have:** Docker, FastAPI, PostgreSQL, Python
- **Min Experience:** 5+ yrs
- **Persisted Run ID (SQLite MCP):** `#1`

| Rank | Candidate | Score | Exp | Decision | File |
| ---: | --- | ---: | ---: | --- | --- |
| 1 | **John Doe** | 94 | 7y | **STRONG HIRE** | `resumes/resume_john_doe.pdf` |
| 2 | **Ananya Sharma** | 94 | 8y | **STRONG HIRE** | `resumes/resume_ananya_sharma.docx` |
| 3 | **Marcus Wright** | 92 | 6y | **STRONG HIRE** | `resumes/resume_marcus_wright.txt` |
| 4 | **Priya Nair** | 85 | 6y | **STRONG HIRE** | `resumes/resume_priya_nair.docx` |
| 5 | **Diego Morales** | 82 | 7y | **STRONG HIRE** | `resumes/resume_diego_morales.txt` |

### Top 3 Side-by-Side Comparison

| Metric | John Doe | Ananya Sharma | Marcus Wright |
| --- | --- | --- | --- |
| Match Score | **94/100** | **94/100** | **92/100** |
| Semantic / Keyword | 82.6 / 100.0 | 81.6 / 100.0 | 80.8 / 100.0 |
| Experience | 7 yrs | 8 yrs | 6 yrs |
| Degree | Bachelors | Masters | Bachelors |
| Matched Skills | 4 | 4 | 4 |
| Gaps | None | None | None |
| Unique Edge | Airflow, Bash, Go | Celery, Grafana, GraphQL | MongoDB |

**Analysis:** **John Doe** ranked ahead of **Ananya Sharma** (94 vs 94, +0 pts) — stronger semantic relevance (82.6 vs 81.6); differentiating skills: Airflow, Bash, Go, Kafka.

Saved report via Filesystem MCP to `output\mcp_match_report.md` (634 bytes).

## Scenario 6: SQLite Analytics DB MCP Stats
### Hiring Pipeline Stats (from Analytics DB MCP Server)
- **Total Match Runs:** 1
- **Total Candidate Evaluations:** 5
- **Average Score:** 89.4/100
- **Decision Breakdown:** {'STRONG HIRE': 5}
