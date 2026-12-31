"""Generate 8 realistic dummy resume files (PDF, DOCX, TXT) in ``resumes/``.

Uses pure Python to emit valid, text-extractable PDF 1.4 documents (no extra PDF
writer dependency needed) and ``python-docx`` for Word documents.

Usage:
    python scripts/generate_sample_resumes.py
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.shared import Pt

ROOT_DIR = Path(__file__).resolve().parent.parent
RESUMES_DIR = ROOT_DIR / "resumes"


def _escape_pdf_text(text: str) -> str:
    """Escape characters that have special meaning inside PDF literal strings."""
    sanitized = (
        text.replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2022", "*")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    sanitized = sanitized.encode("latin-1", errors="replace").decode("latin-1")
    return sanitized.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(lines: Iterable[tuple[str, bool]], max_chars: int = 86) -> list[tuple[str, bool]]:
    """Wrap long resume lines cleanly while preserving blank spacer lines and heading flags."""
    wrapped: list[tuple[str, bool]] = []
    for text, is_bold in lines:
        if not text:
            wrapped.append(("", False))
            continue
        indent = "  " if text.startswith("- ") else ""
        parts = textwrap.wrap(
            text,
            width=max_chars,
            subsequent_indent=indent,
            break_long_words=False,
            break_on_hyphens=False,
        )
        for part in parts or [""]:
            wrapped.append((part, is_bold))
    return wrapped


def write_simple_pdf(output_path: Path, lines: list[tuple[str, bool]]) -> None:
    """Write a clean, multi-page-capable PDF 1.4 file with Helvetica fonts."""
    wrapped = _wrap_lines(lines)
    lines_per_page = 46
    pages_data = [wrapped[i : i + lines_per_page] for i in range(0, len(wrapped), lines_per_page)] or [[]]

    objects: list[bytes] = []

    def add_obj(body: str | bytes) -> int:
        objects.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objects)

    catalog_id = add_obj("")  # placeholder
    pages_id = add_obj("")  # placeholder
    font_regular_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids: list[int] = []
    for page_lines in pages_data:
        commands = ["BT", "50 755 Td"]
        y_first = True
        for text, is_bold in page_lines:
            font_tag = "/F2" if is_bold else "/F1"
            font_size = 12 if is_bold and y_first else (11 if is_bold else 10)
            if not y_first:
                commands.append("0 -15 Td")
            y_first = False
            commands.append(f"{font_tag} {font_size} Tf")
            commands.append(f"({_escape_pdf_text(text)}) Tj")
        commands.append("ET")
        stream_bytes = "\n".join(commands).encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("latin-1")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{obj_num} 0 obj\n".encode("latin-1"))
        pdf.extend(body)
        pdf.extend(b"\nendobj\n")

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))

    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("latin-1")
    )
    output_path.write_bytes(bytes(pdf))


def write_docx_resume(
    output_path: Path,
    name: str,
    title: str,
    contact: str,
    summary: str,
    skills_rows: list[tuple[str, str]],
    experience: list[tuple[str, list[str]]],
    education: str,
) -> None:
    """Create a polished DOCX resume including a structured skills table."""
    doc = Document()
    heading = doc.add_heading(name, level=0)
    heading.runs[0].font.size = Pt(20)
    sub = doc.add_paragraph()
    sub_run = sub.add_run(f"{title}\n{contact}")
    sub_run.bold = True

    doc.add_heading("Professional Summary", level=1)
    doc.add_paragraph(summary)

    doc.add_heading("Technical Skills", level=1)
    table = doc.add_table(rows=1, cols=2)
    table.style = "Light List Accent 1"
    header_cells = table.rows[0].cells
    header_cells[0].text = "Category"
    header_cells[1].text = "Tools & Technologies"
    for category, items in skills_rows:
        row_cells = table.add_row().cells
        row_cells[0].text = category
        row_cells[1].text = items

    doc.add_heading("Work Experience", level=1)
    for role_header, bullets in experience:
        p = doc.add_paragraph()
        p.add_run(role_header).bold = True
        for bullet in bullets:
            doc.add_paragraph(bullet, style="List Bullet")

    doc.add_heading("Education", level=1)
    doc.add_paragraph(education)

    doc.save(str(output_path))


def generate_all() -> list[Path]:
    """Create all 8 sample resume files and return their paths."""
    RESUMES_DIR.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    # 1. resume_john_doe.pdf (explicitly referenced in assignment prompt)
    john_pdf = RESUMES_DIR / "resume_john_doe.pdf"
    write_simple_pdf(
        john_pdf,
        [
            ("John Doe", True),
            ("Senior Backend Engineer", True),
            ("Email: john.doe@example.com | Phone: +1-555-0101 | Austin, TX | github.com/johndoe", False),
            ("", False),
            ("PROFESSIONAL SUMMARY", True),
            (
                "Backend engineer with 6+ years of experience building scalable REST APIs, "
                "event-driven microservices, and data pipelines in Python and Go. Focused on "
                "reliability, low latency, and clean system architecture.",
                False,
            ),
            ("", False),
            ("SKILLS", True),
            ("- Languages: Python, SQL, Go, Bash", False),
            ("- Frameworks: FastAPI, Flask, Django, SQLAlchemy, Pytest", False),
            ("- Data & Messaging: PostgreSQL, Redis, Apache Kafka, RabbitMQ", False),
            ("- Cloud & DevOps: AWS (EC2, ECS, RDS, S3), Docker, Kubernetes, GitHub Actions", False),
            ("", False),
            ("EXPERIENCE", True),
            ("Senior Backend Engineer | CloudScale Inc. (2022 - Present)", True),
            ("- Architected a Python/FastAPI billing platform processing 1.2M daily invoices at 99.98% uptime.", False),
            ("- Reduced p95 API latency from 420ms to 115ms using Redis caching and PostgreSQL indexing.", False),
            ("- Mentored 4 junior engineers and introduced automated Pytest CI checks cutting regressions by 35%.", False),
            ("", False),
            ("Software Engineer | FinPulse Analytics (2020 - 2022)", True),
            ("- Built ETL pipelines in Python and Apache Airflow ingesting 50GB/day of market data.", False),
            ("- Designed Dockerized microservices deployed on AWS ECS with Terraform.", False),
            ("", False),
            ("EDUCATION", True),
            ("B.S. in Computer Science, University of Texas at Austin (2019)", False),
        ],
    )
    created.append(john_pdf)

    # 2. resume_jane_smith.pdf
    jane_pdf = RESUMES_DIR / "resume_jane_smith.pdf"
    write_simple_pdf(
        jane_pdf,
        [
            ("Jane Smith", True),
            ("Data Scientist & Machine Learning Engineer", True),
            ("Email: jane.smith@example.com | Phone: +1-555-0102 | Seattle, WA", False),
            ("", False),
            ("PROFESSIONAL SUMMARY", True),
            (
                "Data scientist with 5 years of experience applying Python, NLP, and deep learning "
                "to customer retention, fraud detection, and recommendation systems.",
                False,
            ),
            ("", False),
            ("SKILLS", True),
            ("- Languages: Python, SQL, R", False),
            ("- ML/NLP: PyTorch, Scikit-learn, XGBoost, Hugging Face Transformers, LangChain", False),
            ("- Data Platforms: Pandas, NumPy, Apache Spark, Snowflake, MLflow", False),
            ("- Visualization: Matplotlib, Plotly, Tableau", False),
            ("", False),
            ("EXPERIENCE", True),
            ("Senior Data Scientist | NorthStar Retail (2023 - Present)", True),
            ("- Deployed a Python churn-prediction model that reduced annual subscriber attrition by 14%.", False),
            ("- Built an LLM-powered support ticket classifier using embeddings and RAG pipelines.", False),
            ("", False),
            ("Machine Learning Engineer | Veridian Health (2021 - 2023)", True),
            ("- Developed clinical text extraction models in PyTorch with 93% F1 score.", False),
            ("- Automated model training and evaluation workflows with MLflow and Docker.", False),
            ("", False),
            ("EDUCATION", True),
            ("M.S. in Data Science, University of Washington (2020)", False),
        ],
    )
    created.append(jane_pdf)

    # 3. resume_arjun_patel.pdf
    arjun_pdf = RESUMES_DIR / "resume_arjun_patel.pdf"
    write_simple_pdf(
        arjun_pdf,
        [
            ("Arjun Patel", True),
            ("Senior Frontend Engineer", True),
            ("Email: arjun.patel@example.com | Phone: +1-555-0103 | Bengaluru, India", False),
            ("", False),
            ("PROFESSIONAL SUMMARY", True),
            (
                "Frontend engineer with 4+ years of experience crafting accessible, high-performance "
                "web applications in React, TypeScript, and Next.js.",
                False,
            ),
            ("", False),
            ("SKILLS", True),
            ("- Languages: TypeScript, JavaScript (ES2023), HTML5, CSS3", False),
            ("- Frameworks: React 19, Next.js, Redux Toolkit, Tailwind CSS", False),
            ("- APIs & Testing: GraphQL, REST, Jest, React Testing Library, Cypress", False),
            ("- Tooling: Vite, Webpack, Storybook, Figma, Vercel", False),
            ("", False),
            ("EXPERIENCE", True),
            ("Senior Frontend Engineer | PixelForge Studio (2023 - Present)", True),
            ("- Led migration from legacy SPA to Next.js App Router, improving Lighthouse score from 64 to 96.", False),
            ("- Built a reusable accessible component library adopted across 6 internal product teams.", False),
            ("", False),
            ("Frontend Developer | CartWave Commerce (2021 - 2023)", True),
            ("- Implemented checkout flows in React and TypeScript serving 250K monthly active users.", False),
            ("- Reduced bundle size by 41% through code splitting and lazy loading.", False),
            ("", False),
            ("EDUCATION", True),
            ("B.Tech in Information Technology, NIT Surathkal (2021)", False),
        ],
    )
    created.append(arjun_pdf)

    # 4. resume_priya_nair.docx
    priya_docx = RESUMES_DIR / "resume_priya_nair.docx"
    write_docx_resume(
        priya_docx,
        name="Priya Nair",
        title="Full Stack Engineer",
        contact="priya.nair@example.com | +1-555-0104 | San Jose, CA",
        summary=(
            "Full stack engineer with 5 years of experience delivering end-to-end SaaS features "
            "using Python (Django/FastAPI) on the backend and React/TypeScript on the frontend."
        ),
        skills_rows=[
            ("Languages", "Python, TypeScript, JavaScript, SQL"),
            ("Backend", "Django, FastAPI, Celery, PostgreSQL, Redis"),
            ("Frontend", "React, Redux, Tailwind CSS, Vite"),
            ("Cloud & DevOps", "AWS, Docker, Kubernetes, GitHub Actions"),
        ],
        experience=[
            (
                "Full Stack Engineer | OrbitWork Collaborative (2022 - Present)",
                [
                    "Built real-time task notifications using Django Channels, Redis, and WebSockets.",
                    "Designed responsive analytics dashboards in React and TypeScript for 15K+ enterprise users.",
                    "Maintained Python REST APIs and automated container builds with Docker and GitHub Actions.",
                ],
            ),
            (
                "Software Engineer | EduSpark Labs (2020 - 2022)",
                [
                    "Developed assessment grading workflows in Python and Celery reducing turnaround time by 60%.",
                    "Collaborated with UX designers to improve WCAG 2.1 AA accessibility across core screens.",
                ],
            ),
        ],
        education="B.S. in Software Engineering, San Jose State University (2020)",
    )
    created.append(priya_docx)

    # 5. resume_michael_chen.docx
    michael_docx = RESUMES_DIR / "resume_michael_chen.docx"
    write_docx_resume(
        michael_docx,
        name="Michael Chen",
        title="DevOps & Cloud Platform Engineer",
        contact="michael.chen@example.com | +1-555-0105 | Denver, CO",
        summary=(
            "Cloud platform engineer with 7 years of experience automating multi-region AWS "
            "infrastructure, Kubernetes clusters, observability stacks, and CI/CD pipelines."
        ),
        skills_rows=[
            ("Cloud", "AWS (EKS, IAM, VPC, RDS, Lambda), GCP"),
            ("IaC & Containers", "Terraform, Helm, Kubernetes, Docker, Ansible"),
            ("Scripting", "Python, Bash, Go"),
            ("Observability", "Prometheus, Grafana, OpenTelemetry, Datadog"),
        ],
        experience=[
            (
                "Lead DevOps Engineer | Stratos Cloud Systems (2021 - Present)",
                [
                    "Migrated 40+ services onto Amazon EKS with Terraform modules, reducing provisioning time from days to 20 minutes.",
                    "Authored Python automation scripts for cost optimization saving $180K annually on AWS spend.",
                    "Built SLO dashboards and alerting rules in Prometheus and Grafana lowering MTTR by 45%.",
                ],
            ),
            (
                "Site Reliability Engineer | HarborPay (2018 - 2021)",
                [
                    "Managed zero-downtime blue/green deployments using Jenkins, Helm, and Argo CD.",
                    "Hardened IAM policies and automated secrets rotation with HashiCorp Vault.",
                ],
            ),
        ],
        education="B.S. in Computer Engineering, University of Colorado Boulder (2018)",
    )
    created.append(michael_docx)

    # 6. resume_sofia_garcia.docx
    sofia_docx = RESUMES_DIR / "resume_sofia_garcia.docx"
    write_docx_resume(
        sofia_docx,
        name="Sofia Garcia",
        title="Senior Product Manager",
        contact="sofia.garcia@example.com | +1-555-0106 | Chicago, IL",
        summary=(
            "Data-driven product manager with 6 years of experience launching B2B SaaS workflows, "
            "leading cross-functional discovery sprints, and growing enterprise activation."
        ),
        skills_rows=[
            ("Product Strategy", "Roadmapping, OKRs, Pricing & Packaging, Competitive Analysis"),
            ("Execution", "Agile/Scrum, Jira, Linear, Confluence, PRDs"),
            ("Analytics", "SQL, Amplitude, Mixpanel, Looker, A/B Testing"),
            ("Design Collaboration", "Figma, User Interviews, Journey Mapping"),
        ],
        experience=[
            (
                "Senior Product Manager | BeaconCRM (2022 - Present)",
                [
                    "Owned workflow automation roadmap increasing annual recurring revenue by $3.4M.",
                    "Partnered with engineering and design to ship self-serve onboarding, raising activation by 22%.",
                    "Conducted 100+ enterprise customer interviews and prioritized quarterly OKRs.",
                ],
            ),
            (
                "Product Manager | MetricFlow (2019 - 2022)",
                [
                    "Launched executive reporting dashboards used by 80% of paying B2B accounts.",
                    "Defined KPI funnels in SQL and Amplitude to guide iterative retention experiments.",
                ],
            ),
        ],
        education="B.A. in Economics, Northwestern University (2018)",
    )
    created.append(sofia_docx)

    # 7. resume_david_kim.txt
    david_txt = RESUMES_DIR / "resume_david_kim.txt"
    david_txt.write_text(
        """David Kim
Java Backend Engineer
Email: david.kim@example.com | Phone: +1-555-0107 | New York, NY

PROFESSIONAL SUMMARY
Backend software engineer with 4 years of experience designing high-throughput
distributed services in Java, Spring Boot, and Apache Kafka for fintech products.

TECHNICAL SKILLS
- Languages: Java 21, SQL, Kotlin
- Frameworks: Spring Boot, Spring Security, Hibernate/JPA, JUnit 5
- Messaging & Databases: Apache Kafka, PostgreSQL, MySQL, MongoDB
- DevOps: Docker, Kubernetes, Jenkins, AWS, Maven

WORK EXPERIENCE
Software Engineer II | MetroBank Digital (2022 - Present)
- Developed payment ledger microservices in Java and Spring Boot handling 800 TPS.
- Implemented idempotent Kafka consumers eliminating duplicate settlement events.
- Increased unit and integration test coverage from 58% to 89% with JUnit and Testcontainers.

Associate Software Engineer | LedgerCore (2020 - 2022)
- Built REST endpoints and role-based authentication using Spring Security and JWT.
- Optimized slow MySQL reporting queries, reducing execution time by 70%.

EDUCATION
B.S. in Computer Science, New York University (2020)
""",
        encoding="utf-8",
    )
    created.append(david_txt)

    # 8. resume_emily_brooks.txt
    emily_txt = RESUMES_DIR / "resume_emily_brooks.txt"
    emily_txt.write_text(
        """Emily Brooks
QA Automation Engineer
Email: emily.brooks@example.com | Phone: +1-555-0108 | Boston, MA

PROFESSIONAL SUMMARY
Detail-oriented QA automation engineer with 3+ years of experience building reliable
end-to-end, API, and regression test suites using Python, Playwright, and Selenium.

TECHNICAL SKILLS
- Languages: Python, JavaScript, SQL
- Automation: Playwright, Selenium WebDriver, Pytest, Postman, Newman
- CI/CD & Tools: GitHub Actions, Jenkins, Jira, Docker, Allure Reports
- Testing Types: Functional, API, Regression, Smoke, Performance Basics

WORK EXPERIENCE
QA Automation Engineer | HarborCloud Software (2023 - Present)
- Engineered a Python and Pytest API test suite covering 240+ REST endpoints.
- Migrated flaky UI tests from Selenium to Playwright, cutting CI execution time by 55%.
- Triaged production defects with engineering teams and tracked quality metrics in Jira.

Junior QA Engineer | CivicTech Solutions (2021 - 2023)
- Executed regression test plans and automated smoke tests for bi-weekly SaaS releases.
- Built Postman collections integrated into GitHub Actions pull request checks.

EDUCATION
B.S. in Information Systems, Northeastern University (2021)
""",
        encoding="utf-8",
    )
    created.append(emily_txt)

    return created


if __name__ == "__main__":
    files = generate_all()
    print(f"Generated {len(files)} sample resumes in {RESUMES_DIR}:")
    for path in files:
        print(f"  - {path.name} ({path.stat().st_size} bytes)")

