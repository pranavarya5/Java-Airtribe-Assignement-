"""Generate a 100-resume corpus (``resumes_100/``) for Part C multi-round screening.

Copies all 32 diverse resumes from Milestone 2 (``../rag-profile-matching/resumes``)
and adds 68 synthetic resumes across 6 engineering & product domains so Round 1
genuinely screens **100 resumes → Top 10 → Deep Analysis → Final Hire/No-Hire**.

Usage:
    python scripts/generate_100_resumes.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
M2_RESUMES_DIR = PROJECT_DIR.parent / "rag-profile-matching" / "resumes"
OUT_DIR = PROJECT_DIR / "resumes_100"

FIRST_NAMES = [
    "Aarav", "Maya", "Liam", "Zara", "Noah", "Anika", "Ethan", "Nadia",
    "Mateo", "Isla", "Rishi", "Freya", "Caleb", "Sana", "Owen", "Tessa",
    "Kabir", "Leah", "Victor", "Amara", "Felix", "Diya", "Sam", "Yuki",
    "Andre", "Kira", "Devon", "Mina", "Theo", "Rhea", "Isaac", "Nora",
    "Jules", "Priyanka", "Ben", "Elena", "Hugo", "Laila", "Arnav", "Sofia",
]

LAST_NAMES = [
    "Bhat", "Carter", "Das", "Evans", "Fisher", "Gupta", "Hayes", "Iyer",
    "Joshi", "Khan", "Lopez", "Malik", "Nair", "Ortiz", "Patel", "Quinn",
    "Roy", "Shah", "Tran", "Ueda", "Vargas", "Walker", "Xu", "Yadav",
]

LOCATIONS = [
    "Austin, TX", "Seattle, WA", "New York, NY", "Bengaluru, India",
    "London, UK", "Berlin, Germany", "Toronto, Canada", "Remote",
    "Chicago, IL", "San Jose, CA", "Pune, India", "Boston, MA",
]

ROLE_TEMPLATES = [
    {
        "group": "python_backend",
        "titles": ["Python Backend Engineer", "Senior Python Engineer", "Backend API Developer"],
        "core_skills": ["Python", "SQL", "REST API", "PostgreSQL", "Docker"],
        "extra_skills": ["FastAPI", "Django", "Flask", "Redis", "AWS", "Kafka", "Kubernetes", "Pytest", "Celery", "RabbitMQ"],
        "company": "StreamCore Systems",
        "bullet": "Built scalable Python microservices and REST APIs backed by PostgreSQL and Docker.",
        "edu": "B.S. in Computer Science, State University (2018)",
    },
    {
        "group": "ml_data",
        "titles": ["Machine Learning Engineer", "Data Scientist", "Applied AI Engineer"],
        "core_skills": ["Python", "SQL", "Machine Learning", "Scikit-learn", "Pandas"],
        "extra_skills": ["PyTorch", "TensorFlow", "NLP", "LLM", "RAG", "Hugging Face", "MLflow", "Spark", "AWS", "Docker", "ChromaDB"],
        "company": "NovaData Labs",
        "bullet": "Trained and deployed production Machine Learning models and NLP pipelines in Python.",
        "edu": "M.S. in Data Science, Technical Institute (2020)",
    },
    {
        "group": "fullstack",
        "titles": ["Full Stack Engineer", "Senior Full Stack Developer", "Web Application Engineer"],
        "core_skills": ["TypeScript", "JavaScript", "React", "SQL", "REST API"],
        "extra_skills": ["Next.js", "Node.js", "Express", "Python", "FastAPI", "Django", "PostgreSQL", "Tailwind CSS", "GraphQL", "Docker", "AWS"],
        "company": "AppHarbor Studio",
        "bullet": "Delivered full stack SaaS workflows with React, TypeScript, and scalable backend APIs.",
        "edu": "B.Tech in Software Engineering, Metro University (2019)",
    },
    {
        "group": "devops",
        "titles": ["DevOps Engineer", "Cloud Platform Engineer", "Site Reliability Engineer"],
        "core_skills": ["AWS", "Docker", "Linux", "CI/CD", "Bash"],
        "extra_skills": ["Kubernetes", "Terraform", "Helm", "Ansible", "GitHub Actions", "Jenkins", "Prometheus", "Grafana", "Python", "GCP"],
        "company": "CloudBridge Ops",
        "bullet": "Automated cloud infrastructure, container orchestration, and CI/CD pipelines for SaaS teams.",
        "edu": "B.S. in Computer Engineering, Valley University (2017)",
    },
    {
        "group": "java_backend",
        "titles": ["Java Backend Engineer", "Spring Boot Developer", "Enterprise Java Engineer"],
        "core_skills": ["Java", "SQL", "Spring Boot", "REST API", "Docker"],
        "extra_skills": ["Kafka", "PostgreSQL", "MySQL", "Redis", "Hibernate", "Spring Security", "JUnit", "Kubernetes", "AWS", "Kotlin"],
        "company": "FinVault Technologies",
        "bullet": "Engineered high-reliability payment microservices using Java, Spring Boot, and PostgreSQL.",
        "edu": "B.S. in Information Technology, Harbor University (2019)",
    },
    {
        "group": "other",
        "titles": ["Frontend Engineer", "Product Manager", "QA Automation Engineer"],
        "core_skills": ["SQL", "Git", "Agile"],
        "extra_skills": ["React", "TypeScript", "Tailwind CSS", "Cypress", "Jest", "Product Management", "Roadmapping", "Jira", "OKRs", "Playwright", "Selenium", "Python", "Pytest"],
        "company": "BrightPath Digital",
        "bullet": "Collaborated cross-functionally to ship high-quality user experiences and release automation.",
        "edu": "B.A. in Computer & Information Science, Lakeview College (2020)",
    },
]


def generate_100(output_dir: Path = OUT_DIR) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    for old in output_dir.iterdir():
        if old.is_file():
            old.unlink()

    copied = 0
    if M2_RESUMES_DIR.exists():
        for src in sorted(M2_RESUMES_DIR.iterdir()):
            if src.is_file() and src.suffix.lower() in {".pdf", ".docx", ".txt"}:
                shutil.copy2(src, output_dir / src.name)
                copied += 1

    target_extra = max(0, 100 - copied)
    for idx in range(target_extra):
        tpl = ROLE_TEMPLATES[idx % len(ROLE_TEMPLATES)]
        first = FIRST_NAMES[idx % len(FIRST_NAMES)]
        last = LAST_NAMES[(idx * 3 + idx // 5) % len(LAST_NAMES)]
        full_name = f"{first} {last}"
        slug = f"synth_{idx + 1:02d}_{first.lower()}_{last.lower()}"
        title = tpl["titles"][idx % len(tpl["titles"])]
        years = 2 + (idx % 8)  # 2 to 9 years
        location = LOCATIONS[idx % len(LOCATIONS)]

        # Pick deterministic varied subset of extra skills
        extras = tpl["extra_skills"]
        picked_extras = [extras[(idx + step) % len(extras)] for step in range(4 + (idx % 3))]
        skills_list = list(dict.fromkeys(tpl["core_skills"] + picked_extras))
        primary = ", ".join(skills_list[:4])
        secondary = ", ".join(skills_list[4:])

        start_year = max(2014, 2026 - years)
        mid_year = min(2025, start_year + max(1, years // 2))

        text = f"""{full_name}
{title}
Email: {slug}@example.com | Location: {location} | Experience: {years} years

PROFESSIONAL SUMMARY
{title} with {years} years of experience delivering production systems with {primary}, and {secondary}. Strong focus on reliability, measurable outcomes, and clean engineering.

TECHNICAL SKILLS
- Core Skills: {primary}
- Additional Technologies: {secondary}

WORK EXPERIENCE
{title} | {tpl['company']} ({mid_year} - Present)
- {tpl['bullet']}
- Partnered with cross-functional teams using {skills_list[0]} and {skills_list[-1]} to improve delivery velocity by {15 + (idx % 35)}%.

Software Engineer | NorthPeak Tech ({start_year} - {mid_year})
- Contributed to core product APIs, automated testing, and performance tuning with {primary}.

EDUCATION
{tpl['edu']}
"""
        (output_dir / f"resume_{slug}.txt").write_text(text, encoding="utf-8")

    return len(list(output_dir.iterdir()))


if __name__ == "__main__":
    total = generate_100()
    print(f"Prepared {total} resumes in {OUT_DIR}")

