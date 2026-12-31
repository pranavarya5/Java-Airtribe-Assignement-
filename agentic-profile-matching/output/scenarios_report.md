# Agentic Profile Matching — Test Conversation Scenarios

## Scenario 1: Natural Language Search & Side-by-Side Comparison

**User:** Find me candidates with React and 3+ years experience

**Trace:**
- `[Node: parse_jd] intent='new_search' (shortlist_size=0)`
- `[Node: extract_requirements] tool=extract_requirements -> role='Find me candidates with React and 3+ years experience', must=['React'], nice=[], min_yrs=3.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 7/7 qualified candidates in 1144.2 ms`
- `[Node: rank_candidates] ranked top 7 candidates with strengths, gaps & suggestions`
- `[Node: generate_report] generated explainable Markdown report (1264 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Find me candidates with React and 3+ years experience
- **Must-Have Skills:** React
- **Nice-to-Have Skills:** None specified
- **Minimum Experience:** 3+ years
- **Candidates Shortlisted:** 7

### Top Ranked Candidates
1. **Chloe Bennett** — **82/100** | `resumes/resume_chloe_bennett.txt` | 4 yrs | **STRONG HIRE**
   - *Strengths:* Matches 1/1 must-have skill(s): React; Exceeds experience bar (4 yrs vs 3+ yrs)
   - *Gaps:* None
2. **Lucas Meyer** — **80/100** | `resumes/resume_lucas_meyer.pdf` | 5 yrs | **HIRE**
   - *Strengths:* Matches 1/1 must-have skill(s): React; Exceeds experience bar (5 yrs vs 3+ yrs)
   - *Gaps:* None
3. **Arjun Patel** — **80/100** | `resumes/resume_arjun_patel.pdf` | 5 yrs | **HIRE**
   - *Strengths:* Matches 1/1 must-have skill(s): React; Exceeds experience bar (5 yrs vs 3+ yrs)
   - *Gaps:* None
4. **Diego Morales** — **79/100** | `resumes/resume_diego_morales.txt` | 7 yrs | **HIRE**
   - *Strengths:* Matches 1/1 must-have skill(s): React; Exceeds experience bar (7 yrs vs 3+ yrs)
   - *Gaps:* None
5. **Aisha Rahman** — **78/100** | `resumes/resume_aisha_rahman.docx` | 4 yrs | **HIRE**
   - *Strengths:* Matches 1/1 must-have skill(s): React; Exceeds experience bar (4 yrs vs 3+ yrs)
   - *Gaps:* None

---

**User:** Compare the top 3 matches side by side

**Trace:**
- `[Node: parse_jd] intent='compare' (shortlist_size=7)`
- `[Node: generate_report] tool=compare_candidates(['Chloe Bennett', 'Lucas Meyer', 'Arjun Patel'])`
- `[Node: human_feedback_loop] ready for next user turn -> END`

### Side-by-Side Candidate Comparison

| Metric | Chloe Bennett | Lucas Meyer | Arjun Patel |
| --- | --- | --- | --- |
| Match Score | **82/100** | **80/100** | **80/100** |
| Semantic / Keyword | 64.1 / 100.0 | 59.6 / 100.0 | 58.9 / 100.0 |
| Experience | 4 yrs | 5 yrs | 5 yrs |
| Degree | Bachelors | Bachelors | Bachelors |
| Matched Skills | 1 | 1 | 1 |
| Gaps | None | None | None |
| Unique Edge | Figma | Docker, Express, Node.js | — |

**Analysis:** **Chloe Bennett** ranked ahead of **Lucas Meyer** (82 vs 80, +2 pts) — stronger semantic relevance (64.1 vs 59.6); differentiating skills: Figma.

**Shared Skills:** CSS, HTML, JavaScript, Next.js, React, Tailwind CSS, TypeScript

---

## Scenario 2: Iterative Refinement & Rank-Change Explanation

**User:** Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, PostgreSQL, Docker, AWS. Nice to have: Redis, Kafka.

**Trace:**
- `[Node: parse_jd] intent='new_search' (shortlist_size=0)`
- `[Node: extract_requirements] tool=extract_requirements -> role='Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, Post', must=['AWS', 'Docker', 'FastAPI', 'PostgreSQL', 'Python'], nice=['Kafka', 'Redis'], min_yrs=5.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 5/5 qualified candidates in 706.5 ms`
- `[Node: rank_candidates] ranked top 5 candidates with strengths, gaps & suggestions`
- `[Node: generate_report] generated explainable Markdown report (1873 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, Post
- **Must-Have Skills:** AWS, Docker, FastAPI, PostgreSQL, Python
- **Nice-to-Have Skills:** Kafka, Redis
- **Minimum Experience:** 5+ years
- **Candidates Shortlisted:** 5

### Top Ranked Candidates
1. **John Doe** — **100/100** | `resumes/resume_john_doe.pdf` | 7 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): Kafka, Redis
   - *Gaps:* None
2. **Ananya Sharma** — **97/100** | `resumes/resume_ananya_sharma.docx` | 8 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): Redis
   - *Gaps:* Kafka
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kafka) to strengthen fit.
3. **Marcus Wright** — **92/100** | `resumes/resume_marcus_wright.txt` | 6 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): Redis
   - *Gaps:* Kafka
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kafka) to strengthen fit.
4. **Priya Nair** — **88/100** | `resumes/resume_priya_nair.docx` | 6 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): Redis
   - *Gaps:* Kafka
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kafka) to strengthen fit.
5. **Diego Morales** — **77/100** | `resumes/resume_diego_morales.txt` | 7 yrs | **HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, Docker, FastAPI, PostgreSQL, Python; Exceeds experience bar (7 yrs vs 5+ yrs)
   - *Gaps:* Kafka, Redis
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kafka, Redis) to strengthen fit.

---

**User:** Now require Kubernetes and 6+ years experience

**Trace:**
- `[Node: parse_jd] intent='refine' (shortlist_size=5)`
- `[Node: extract_requirements] tool=extract_requirements (merge) -> must=['AWS', 'Docker', 'FastAPI', 'Kubernetes', 'PostgreSQL', 'Python'], nice=['Kafka', 'Redis'], min_yrs=6.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 3/3 qualified candidates in 886.2 ms`
- `[Node: rank_candidates] re-ranked 3 candidates & computed 4 rank changes`
- `[Node: generate_report] generated explainable Markdown report (1512 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, Post
- **Must-Have Skills:** AWS, Docker, FastAPI, Kubernetes, PostgreSQL, Python
- **Nice-to-Have Skills:** Kafka, Redis
- **Minimum Experience:** 6+ years
- **Candidates Shortlisted:** 3

### Ranking Changes After Refinement
- **#1 John Doe**: stayed at #1 (0 pts -> 100/100)
- **#2 Ananya Sharma**: stayed at #2 (-1 pts -> 96/100)
- **#3 Priya Nair**: moved UP 1 (was #4, 0 pts -> 88/100)
- **Filtered out** by updated must-have criteria: Marcus Wright (was #3), Diego Morales (was #5)

### Top Ranked Candidates
1. **John Doe** — **100/100** | `resumes/resume_john_doe.pdf` | 7 yrs | **STRONG HIRE**
   - *Strengths:* Matches 6/6 must-have skill(s): AWS, Docker, FastAPI, Kubernetes, PostgreSQL; Adds bonus skill(s): Kafka, Redis
   - *Gaps:* None
2. **Ananya Sharma** — **96/100** | `resumes/resume_ananya_sharma.docx` | 8 yrs | **STRONG HIRE**
   - *Strengths:* Matches 6/6 must-have skill(s): AWS, Docker, FastAPI, Kubernetes, PostgreSQL; Adds bonus skill(s): Redis
   - *Gaps:* Kafka
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kafka) to strengthen fit.
3. **Priya Nair** — **88/100** | `resumes/resume_priya_nair.docx` | 6 yrs | **STRONG HIRE**
   - *Strengths:* Matches 6/6 must-have skill(s): AWS, Docker, FastAPI, Kubernetes, PostgreSQL; Adds bonus skill(s): Redis
   - *Gaps:* Kafka
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kafka) to strengthen fit.

---

## Scenario 3: Pairwise Explanation ('Why did X rank higher than Y?')

**User:** Looking for a Senior Machine Learning Scientist with 4+ years experience in Python, PyTorch, Machine Learning, and NLP.

**Trace:**
- `[Node: parse_jd] intent='new_search' (shortlist_size=0)`
- `[Node: extract_requirements] tool=extract_requirements -> role='Senior Machine Learning Scientist', must=['Machine Learning', 'NLP', 'PyTorch', 'Python'], nice=[], min_yrs=4.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 3/3 qualified candidates in 787.5 ms`
- `[Node: rank_candidates] ranked top 3 candidates with strengths, gaps & suggestions`
- `[Node: generate_report] generated explainable Markdown report (972 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Senior Machine Learning Scientist
- **Must-Have Skills:** Machine Learning, NLP, PyTorch, Python
- **Nice-to-Have Skills:** None specified
- **Minimum Experience:** 4+ years
- **Candidates Shortlisted:** 3

### Top Ranked Candidates
1. **Rohan Mehta** — **88/100** | `resumes/resume_rohan_mehta.docx` | 7 yrs | **STRONG HIRE**
   - *Strengths:* Matches 4/4 must-have skill(s): Machine Learning, NLP, PyTorch, Python; Exceeds experience bar (7 yrs vs 4+ yrs)
   - *Gaps:* None
2. **Jane Smith** — **88/100** | `resumes/resume_jane_smith.pdf` | 6 yrs | **STRONG HIRE**
   - *Strengths:* Matches 4/4 must-have skill(s): Machine Learning, NLP, PyTorch, Python; Exceeds experience bar (6 yrs vs 4+ yrs)
   - *Gaps:* None
3. **Mei-Ling Zhao** — **78/100** | `resumes/resume_mei_ling_zhao.docx` | 4 yrs | **HIRE**
   - *Strengths:* Matches 4/4 must-have skill(s): Machine Learning, NLP, PyTorch, Python; Exceeds experience bar (4 yrs vs 4+ yrs)
   - *Gaps:* None

---

**User:** Why did Jane rank higher than Rohan?

**Trace:**
- `[Node: parse_jd] intent='explain_pair' (shortlist_size=3)`
- `[Node: generate_report] tool=compare_candidates(['Rohan Mehta', 'Jane Smith'])`
- `[Node: human_feedback_loop] ready for next user turn -> END`

### Head-to-Head Explanation

| Metric | Rohan Mehta | Jane Smith |
| --- | --- | --- |
| Match Score | **88/100** | **88/100** |
| Semantic / Keyword | 70.3 / 100.0 | 73.1 / 100.0 |
| Experience | 7 yrs | 6 yrs |
| Degree | PhD | Masters |
| Matched Skills | 4 | 4 |
| Gaps | None | None |
| Unique Edge | ChromaDB, Deep Learning, FastAPI | Kubernetes, LangChain, R |

**Analysis:** **Rohan Mehta** ranked ahead of **Jane Smith** (88 vs 88, +0 pts) — more experience (7 yrs vs 6 yrs); differentiating skills: ChromaDB, Deep Learning, FastAPI, TensorFlow.

**Shared Skills:** AWS, Docker, Hugging Face, LLM, MLflow, Machine Learning, NLP, PyTorch, Python, RAG

---

## Scenario 4: Interview Questions & Save Explainable Report

**User:** Lead DevOps Engineer with 5+ years experience in Kubernetes, Terraform, AWS, Docker, CI/CD.

**Trace:**
- `[Node: parse_jd] intent='new_search' (shortlist_size=0)`
- `[Node: extract_requirements] tool=extract_requirements -> role='Lead DevOps Engineer with 5+ years experience in Kubernetes, Terraform, AWS, Doc', must=['AWS', 'CI/CD', 'Docker', 'Kubernetes', 'Terraform'], nice=[], min_yrs=5.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 4/4 qualified candidates in 559.4 ms`
- `[Node: rank_candidates] ranked top 4 candidates with strengths, gaps & suggestions`
- `[Node: generate_report] generated explainable Markdown report (1301 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Lead DevOps Engineer with 5+ years experience in Kubernetes, Terraform, AWS, Doc
- **Must-Have Skills:** AWS, CI/CD, Docker, Kubernetes, Terraform
- **Nice-to-Have Skills:** None specified
- **Minimum Experience:** 5+ years
- **Candidates Shortlisted:** 4

### Top Ranked Candidates
1. **Michael Chen** — **92/100** | `resumes/resume_michael_chen.docx` | 8 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, CI/CD, Docker, Kubernetes, Terraform; Exceeds experience bar (8 yrs vs 5+ yrs)
   - *Gaps:* None
2. **Vikram Desai** — **92/100** | `resumes/resume_vikram_desai.txt` | 5 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, CI/CD, Docker, Kubernetes, Terraform; Exceeds experience bar (5 yrs vs 5+ yrs)
   - *Gaps:* None
3. **Claire Dubois** — **90/100** | `resumes/resume_claire_dubois.docx` | 6 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, CI/CD, Docker, Kubernetes, Terraform; Exceeds experience bar (6 yrs vs 5+ yrs)
   - *Gaps:* None
4. **Fatima Al-Mansoor** — **88/100** | `resumes/resume_fatima_al_mansoor.pdf` | 6 yrs | **STRONG HIRE**
   - *Strengths:* Matches 5/5 must-have skill(s): AWS, CI/CD, Docker, Kubernetes, Terraform; Exceeds experience bar (6 yrs vs 5+ yrs)
   - *Gaps:* None

---

**User:** Generate interview questions for the top candidate

**Trace:**
- `[Node: parse_jd] intent='interview_questions' (shortlist_size=4)`
- `[Node: generate_report] tool=generate_interview_questions('Michael Chen')`
- `[Node: human_feedback_loop] ready for next user turn -> END`

### Screening Interview Questions: Michael Chen (Score: 92/100)

**Technical Depth**
1. You listed **AWS** as a core strength — walk through a production architecture decision where it solved a scaling or reliability bottleneck.
2. How do you design automated testing, observability, and rollback safety when shipping services using AWS, CI/CD?
3. How did you integrate **Docker** into your workflow, and what trade-offs did you evaluate against alternatives?

**Gap & Ramp-Up Probing**
1. Your profile covers all target skills for Lead DevOps Engineer with 5+ years experience in Kubernetes, Terraform, AWS, Doc. Which area would you still want to deepen most in your first 90 days?

**Resume & System Deep-Dive**
1. Across your 8 years of experience, walk through the project with the highest measurable business or latency impact.
2. Tell me about a time a production incident changed how your team designed or monitored systems afterward.

**Behavioral & Role Fit**
1. Why are you excited about transitioning into a **Lead DevOps Engineer with 5+ years experience in Kubernetes, Terraform, AWS, Doc** role at this stage of your career?
2. Describe a technical disagreement with a teammate or stakeholder and how you reached a data-driven resolution.

---

**User:** Save report to output/devops_match_report.md

**Trace:**
- `[Node: parse_jd] intent='save_report' (shortlist_size=4)`
- `[Node: generate_report] tool=write_file('output/devops_match_report.md') -> success=True`
- `[Node: human_feedback_loop] ready for next user turn -> END`

Saved report to `output\devops_match_report.md` (1255 bytes).

---

## Scenario 5: Borderline Candidate Improvement Tips & Nice-to-Have Refinement

**User:** Java Backend Engineer with 3+ years experience in Java, Spring Boot, Kafka.

**Trace:**
- `[Node: parse_jd] intent='new_search' (shortlist_size=0)`
- `[Node: extract_requirements] tool=extract_requirements -> role='Java Backend Engineer with 3+ years experience in Java, Spring Boot, Kafka.', must=['Java', 'Kafka', 'Spring Boot'], nice=[], min_yrs=3.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 5/5 qualified candidates in 246.2 ms`
- `[Node: rank_candidates] ranked top 5 candidates with strengths, gaps & suggestions`
- `[Node: generate_report] generated explainable Markdown report (1429 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Java Backend Engineer with 3+ years experience in Java, Spring Boot, Kafka.
- **Must-Have Skills:** Java, Kafka, Spring Boot
- **Nice-to-Have Skills:** None specified
- **Minimum Experience:** 3+ years
- **Candidates Shortlisted:** 5

### Top Ranked Candidates
1. **Giulia Ferrari** — **93/100** | `resumes/resume_giulia_ferrari.docx` | 7 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Exceeds experience bar (7 yrs vs 3+ yrs)
   - *Gaps:* None
2. **David Kim** — **93/100** | `resumes/resume_david_kim.txt` | 5 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Exceeds experience bar (5 yrs vs 3+ yrs)
   - *Gaps:* None
3. **Sara Lindqvist** — **93/100** | `resumes/resume_sara_lindqvist.docx` | 4 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Exceeds experience bar (4 yrs vs 3+ yrs)
   - *Gaps:* None
4. **Karthik Rao** — **92/100** | `resumes/resume_karthik_rao.pdf` | 8 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Exceeds experience bar (8 yrs vs 3+ yrs)
   - *Gaps:* None
5. **Aditya Verma** — **90/100** | `resumes/resume_aditya_verma.pdf` | 3 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Exceeds experience bar (3 yrs vs 3+ yrs)
   - *Gaps:* None

---

**User:** Prefer candidates with Kubernetes and Redis as nice to have

**Trace:**
- `[Node: parse_jd] intent='refine' (shortlist_size=5)`
- `[Node: extract_requirements] tool=extract_requirements (merge) -> must=['Java', 'Kafka', 'Spring Boot'], nice=['Kubernetes', 'Redis'], min_yrs=3.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 5/5 qualified candidates in 265.2 ms`
- `[Node: rank_candidates] re-ranked 5 candidates & computed 5 rank changes`
- `[Node: generate_report] generated explainable Markdown report (1971 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Java Backend Engineer with 3+ years experience in Java, Spring Boot, Kafka.
- **Must-Have Skills:** Java, Kafka, Spring Boot
- **Nice-to-Have Skills:** Kubernetes, Redis
- **Minimum Experience:** 3+ years
- **Candidates Shortlisted:** 5

### Ranking Changes After Refinement
- **#1 Karthik Rao**: moved UP 3 (was #4, +7 pts -> 99/100)
- **#2 David Kim**: stayed at #2 (+6 pts -> 99/100)
- **#3 Giulia Ferrari**: moved DOWN 2 (was #1, +5 pts -> 98/100)
- **#4 Sara Lindqvist**: moved DOWN 1 (was #3, -1 pts -> 92/100)
- **#5 Aditya Verma**: stayed at #5 (-12 pts -> 78/100)

### Top Ranked Candidates
1. **Karthik Rao** — **99/100** | `resumes/resume_karthik_rao.pdf` | 8 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Adds bonus skill(s): Kubernetes, Redis
   - *Gaps:* None
2. **David Kim** — **99/100** | `resumes/resume_david_kim.txt` | 5 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Adds bonus skill(s): Kubernetes, Redis
   - *Gaps:* None
3. **Giulia Ferrari** — **98/100** | `resumes/resume_giulia_ferrari.docx` | 7 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Adds bonus skill(s): Kubernetes, Redis
   - *Gaps:* None
4. **Sara Lindqvist** — **92/100** | `resumes/resume_sara_lindqvist.docx` | 4 yrs | **STRONG HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Adds bonus skill(s): Redis
   - *Gaps:* Kubernetes
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kubernetes) to strengthen fit.
5. **Aditya Verma** — **78/100** | `resumes/resume_aditya_verma.pdf` | 3 yrs | **HIRE**
   - *Strengths:* Matches 3/3 must-have skill(s): Java, Kafka, Spring Boot; Exceeds experience bar (3 yrs vs 3+ yrs)
   - *Gaps:* Kubernetes, Redis
   - *Improvement Tip:* Highlight any exposure to nice-to-have skills (Kubernetes, Redis) to strengthen fit.

---

## Scenario 6: Multi-Round Screening (100 Resumes -> Top 10 -> Deep Analysis -> Final Hire/No-Hire)

**User:** Run multi-round screening on 100 resumes for a Senior Python Backend Engineer requiring 5+ years Python, FastAPI, PostgreSQL, Docker. Nice to have: AWS, Redis, Kubernetes.

**Trace:**
- `[Node: parse_jd] intent='multi_round_screen' (shortlist_size=0)`
- `[Node: extract_requirements] tool=extract_requirements -> role='Senior Python Backend Engineer', must=['Docker', 'FastAPI', 'PostgreSQL', 'Python'], nice=['AWS', 'Kubernetes', 'Redis'], min_yrs=5.0`
- `[Node: search_resumes] tool=rag_search_resumes -> retrieved 7/7 qualified candidates in 376.1 ms`
- `[Node: rank_candidates] ranked top 7 candidates with strengths, gaps & suggestions`
- `[Node: rank_candidates] multi-round screening complete: 100 resumes -> R1(7) -> R2 deep read(7) -> R3 decisions(7)`
- `[Node: generate_report] generated explainable Markdown report (3162 chars)`
- `[Node: human_feedback_loop] ready for next user turn -> END`

## Match Report: Senior Python Backend Engineer
- **Must-Have Skills:** Docker, FastAPI, PostgreSQL, Python
- **Nice-to-Have Skills:** AWS, Kubernetes, Redis
- **Minimum Experience:** 5+ years
- **Candidates Shortlisted:** 7

### Round 1: Initial Screen (Top 7 from 100 Resumes)
1. **Ananya Sharma** — 94/100 (`resumes_100/resume_ananya_sharma.docx`)
2. **John Doe** — 94/100 (`resumes_100/resume_john_doe.pdf`)
3. **Priya Nair** — 89/100 (`resumes_100/resume_priya_nair.docx`)
4. **Marcus Wright** — 86/100 (`resumes_100/resume_marcus_wright.txt`)
5. **Isaac Bhat** — 82/100 (`resumes_100/resume_synth_31_isaac_bhat.txt`)
6. **Felix Bhat** — 80/100 (`resumes_100/resume_synth_61_felix_bhat.txt`)
7. **Diego Morales** — 72/100 (`resumes_100/resume_diego_morales.txt`)

### Round 2: Deep Analysis (Strengths, Gaps & Improvement Suggestions)
- **Ananya Sharma** (94/100, 8 yrs, Masters)
  - *Strengths:* Matches 4/4 must-have skill(s): Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): AWS, Kubernetes, Redis
  - *Gaps:* None
  - *Improvement Suggestion:* Profile is strong — prepare deep-dive metrics on system architecture trade-offs for final interviews.
- **John Doe** (94/100, 7 yrs, Bachelors)
  - *Strengths:* Matches 4/4 must-have skill(s): Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): AWS, Kubernetes, Redis
  - *Gaps:* None
  - *Improvement Suggestion:* Profile is strong — prepare deep-dive metrics on system architecture trade-offs for final interviews.
- **Priya Nair** (89/100, 6 yrs, Bachelors)
  - *Strengths:* Matches 4/4 must-have skill(s): Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): AWS, Kubernetes, Redis
  - *Gaps:* None
  - *Improvement Suggestion:* Profile is strong — prepare deep-dive metrics on system architecture trade-offs for final interviews.
- **Marcus Wright** (86/100, 6 yrs, Bachelors)
  - *Strengths:* Matches 4/4 must-have skill(s): Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): AWS, Redis
  - *Gaps:* Kubernetes
  - *Improvement Suggestion:* Highlight any exposure to nice-to-have skills (Kubernetes) to strengthen fit.
- **Isaac Bhat** (82/100, 8 yrs, Bachelors)
  - *Strengths:* Matches 4/4 must-have skill(s): Docker, FastAPI, PostgreSQL, Python; Adds bonus skill(s): Redis
  - *Gaps:* AWS, Kubernetes
  - *Improvement Suggestion:* Highlight any exposure to nice-to-have skills (AWS, Kubernetes) to strengthen fit.

### Round 3: Final Hire / No-Hire Recommendations
| Candidate | Score | Recommendation | Rationale |
| --- | ---: | --- | --- |
| Ananya Sharma | 94 | **STRONG HIRE** | High confidence — fast-track to final panel. |
| John Doe | 94 | **STRONG HIRE** | High confidence — fast-track to final panel. |
| Priya Nair | 89 | **STRONG HIRE** | High confidence — fast-track to final panel. |
| Marcus Wright | 86 | **STRONG HIRE** | High confidence — fast-track to final panel. |
| Isaac Bhat | 82 | **STRONG HIRE** | High confidence — fast-track to final panel. |
| Felix Bhat | 80 | **HIRE** | Solid match across core requirements — advance to technical round. |
| Diego Morales | 72 | **HIRE** | Solid match across core requirements — advance to technical round. |
