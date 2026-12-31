"""Generate 32 diverse dummy resumes (PDF, DOCX, TXT) and 6 job descriptions.

Creates:
- ``resumes/``: 32 realistic resumes across 6 role families (11 PDF, 11 DOCX, 10 TXT)
- ``job_descriptions/``: 6 realistic JDs plus ``ground_truth.json`` for RAG evaluation

Uses pure Python for valid text-extractable PDF 1.4 documents and ``python-docx``
for Word documents with structured skills tables.

Usage:
    python scripts/generate_dataset.py
"""

from __future__ import annotations

import json
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.shared import Pt

ROOT_DIR = Path(__file__).resolve().parent.parent
RESUMES_DIR = ROOT_DIR / "resumes"
JDS_DIR = ROOT_DIR / "job_descriptions"


@dataclass(frozen=True)
class ResumeSpec:
    slug: str
    fmt: str  # pdf, docx, txt
    role_group: str
    name: str
    title: str
    years: int
    location: str
    summary: str
    skills: dict[str, list[str]]
    experience: list[tuple[str, str, list[str]]]  # (role_company, period, bullets)
    education: str
    certifications: str = ""


def _escape_pdf_text(text: str) -> str:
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


def write_pdf_resume(output_path: Path, spec: ResumeSpec) -> None:
    email = f"{spec.slug.replace('_', '.')}@example.com"
    lines: list[tuple[str, bool]] = [
        (spec.name, True),
        (spec.title, True),
        (f"Email: {email} | Location: {spec.location} | Experience: {spec.years} years", False),
        ("", False),
        ("PROFESSIONAL SUMMARY", True),
        (spec.summary, False),
        ("", False),
        ("TECHNICAL SKILLS", True),
    ]
    for category, items in spec.skills.items():
        lines.append((f"- {category}: {', '.join(items)}", False))

    lines.extend([("", False), ("WORK EXPERIENCE", True)])
    for role_company, period, bullets in spec.experience:
        lines.append((f"{role_company} ({period})", True))
        for bullet in bullets:
            lines.append((f"- {bullet}", False))
        lines.append(("", False))

    lines.append(("EDUCATION", True))
    lines.append((spec.education, False))
    if spec.certifications:
        lines.extend([("", False), ("CERTIFICATIONS", True), (spec.certifications, False)])

    wrapped = _wrap_lines(lines)
    lines_per_page = 46
    pages_data = [wrapped[i : i + lines_per_page] for i in range(0, len(wrapped), lines_per_page)] or [[]]

    objects: list[bytes] = []

    def add_obj(body: str | bytes) -> int:
        objects.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objects)

    catalog_id = add_obj("")
    pages_id = add_obj("")
    font_regular_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids: list[int] = []
    for page_lines in pages_data:
        commands = ["BT", "50 755 Td"]
        first = True
        for text, is_bold in page_lines:
            font_tag = "/F2" if is_bold else "/F1"
            font_size = 12 if is_bold and first else (11 if is_bold else 10)
            if not first:
                commands.append("0 -15 Td")
            first = False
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


def write_docx_resume(output_path: Path, spec: ResumeSpec) -> None:
    email = f"{spec.slug.replace('_', '.')}@example.com"
    doc = Document()
    h = doc.add_heading(spec.name, level=0)
    h.runs[0].font.size = Pt(18)
    p_sub = doc.add_paragraph()
    p_sub.add_run(f"{spec.title}\nEmail: {email} | Location: {spec.location} | Experience: {spec.years} years").bold = True

    doc.add_heading("Professional Summary", level=1)
    doc.add_paragraph(spec.summary)

    doc.add_heading("Technical Skills", level=1)
    table = doc.add_table(rows=1, cols=2)
    table.style = "Light List Accent 1"
    table.rows[0].cells[0].text = "Category"
    table.rows[0].cells[1].text = "Skills"
    for category, items in spec.skills.items():
        cells = table.add_row().cells
        cells[0].text = category
        cells[1].text = ", ".join(items)

    doc.add_heading("Work Experience", level=1)
    for role_company, period, bullets in spec.experience:
        p = doc.add_paragraph()
        p.add_run(f"{role_company} ({period})").bold = True
        for bullet in bullets:
            doc.add_paragraph(bullet, style="List Bullet")

    doc.add_heading("Education", level=1)
    doc.add_paragraph(spec.education)

    if spec.certifications:
        doc.add_heading("Certifications", level=1)
        doc.add_paragraph(spec.certifications)

    doc.save(str(output_path))


def write_txt_resume(output_path: Path, spec: ResumeSpec) -> None:
    email = f"{spec.slug.replace('_', '.')}@example.com"
    parts = [
        spec.name,
        spec.title,
        f"Email: {email} | Location: {spec.location} | Experience: {spec.years} years",
        "",
        "PROFESSIONAL SUMMARY",
        spec.summary,
        "",
        "TECHNICAL SKILLS",
    ]
    for category, items in spec.skills.items():
        parts.append(f"- {category}: {', '.join(items)}")
    parts.extend(["", "WORK EXPERIENCE"])
    for role_company, period, bullets in spec.experience:
        parts.append(f"{role_company} ({period})")
        for bullet in bullets:
            parts.append(f"- {bullet}")
        parts.append("")
    parts.extend(["EDUCATION", spec.education])
    if spec.certifications:
        parts.extend(["", "CERTIFICATIONS", spec.certifications])
    output_path.write_text("\n".join(parts) + "\n", encoding="utf-8")


RESUMES: list[ResumeSpec] = [
    # --- Group 1: Python / Backend Engineers (6) ---
    ResumeSpec(
        slug="john_doe",
        fmt="pdf",
        role_group="python_backend",
        name="John Doe",
        title="Senior Python Backend Engineer",
        years=7,
        location="Austin, TX",
        summary="Senior backend engineer with 7 years of experience building scalable REST APIs, distributed microservices, and data pipelines in Python, FastAPI, PostgreSQL, and AWS.",
        skills={"Languages": ["Python", "SQL", "Go", "Bash"], "Frameworks": ["FastAPI", "Django", "Flask", "SQLAlchemy", "Pytest"], "Data & Cloud": ["PostgreSQL", "Redis", "Kafka", "AWS", "Docker", "Kubernetes"]},
        experience=[
            ("Senior Backend Engineer | CloudScale Inc.", "2022 - Present", [
                "Architected Python/FastAPI billing microservices handling 1.5M daily requests at 99.98% uptime.",
                "Cut p95 latency from 420ms to 110ms using Redis caching and PostgreSQL composite indexing.",
                "Mentored 5 backend engineers and standardized automated Pytest CI pipelines on GitHub Actions.",
            ]),
            ("Backend Engineer | FinPulse Analytics", "2019 - 2022", [
                "Built high-volume ETL pipelines in Python, Airflow, and AWS S3 processing 60GB/day.",
                "Containerized services with Docker and deployed to AWS ECS with Terraform.",
            ]),
        ],
        education="B.S. in Computer Science, University of Texas at Austin (2019)",
        certifications="AWS Certified Solutions Architect - Associate",
    ),
    ResumeSpec(
        slug="ananya_sharma",
        fmt="docx",
        role_group="python_backend",
        name="Ananya Sharma",
        title="Staff Python Backend Engineer",
        years=8,
        location="Bengaluru, India",
        summary="Staff backend engineer with 8 years of experience architecting high-throughput Python platforms, event-driven APIs, and multi-tenant SaaS systems on AWS.",
        skills={"Languages": ["Python", "SQL", "TypeScript"], "Backend": ["FastAPI", "Django", "Celery", "GraphQL", "REST API"], "Infrastructure": ["PostgreSQL", "Redis", "RabbitMQ", "AWS", "Docker", "Kubernetes"]},
        experience=[
            ("Staff Backend Engineer | PulseGrid", "2021 - Present", [
                "Designed async FastAPI ingestion services processing 10,000 events/sec backed by PostgreSQL and Redis.",
                "Reduced cloud compute costs by 32% through profiling, batching, and Kubernetes autoscaling.",
            ]),
            ("Software Engineer | CodeMint", "2018 - 2021", [
                "Migrated monolith endpoints into Python/Django REST microservices with Celery task queues.",
                "Implemented OAuth2, JWT authentication, and observability dashboards in Prometheus and Grafana.",
            ]),
        ],
        education="M.Tech in Computer Science, IISc Bengaluru (2018)",
    ),
    ResumeSpec(
        slug="marcus_wright",
        fmt="txt",
        role_group="python_backend",
        name="Marcus Wright",
        title="Senior Backend Engineer (Python)",
        years=6,
        location="Chicago, IL",
        summary="Backend engineer with 6 years of experience specializing in Python API development, asynchronous workers, PostgreSQL performance tuning, and AWS serverless systems.",
        skills={"Languages": ["Python", "SQL"], "Frameworks": ["FastAPI", "Flask", "SQLAlchemy", "Pytest"], "Cloud & DB": ["PostgreSQL", "MongoDB", "Redis", "AWS", "Docker", "Terraform"]},
        experience=[
            ("Senior Backend Engineer | FreightLoop", "2022 - Present", [
                "Built real-time shipment tracking APIs in Python and FastAPI serving 400+ enterprise customers.",
                "Automated deployment pipelines via GitHub Actions, Docker, and AWS Lambda.",
            ]),
            ("Python Developer | ClearHealth", "2020 - 2022", [
                "Developed HIPAA-compliant Flask REST services and PostgreSQL schemas for clinical scheduling.",
            ]),
        ],
        education="B.S. in Computer Science, University of Illinois Urbana-Champaign (2019)",
    ),
    ResumeSpec(
        slug="nina_kovacs",
        fmt="pdf",
        role_group="python_backend",
        name="Nina Kovacs",
        title="Python Backend Engineer",
        years=4,
        location="Remote (EU)",
        summary="Backend developer with 4 years of experience delivering REST APIs, background jobs, and automated test suites using Python, Django, Celery, and PostgreSQL.",
        skills={"Languages": ["Python", "SQL"], "Frameworks": ["Django", "FastAPI", "Celery", "Pytest"], "Data & Tools": ["PostgreSQL", "Redis", "Docker", "GitHub Actions", "Linux"]},
        experience=[
            ("Backend Engineer | LedgerLeaf", "2022 - Present", [
                "Maintained Django REST APIs powering invoicing workflows for 20,000 SMB accounts.",
                "Improved background report generation speed by 3x using Celery and Redis.",
            ]),
            ("Junior Python Engineer | NetHarbor", "2021 - 2022", [
                "Wrote API integration tests in Pytest and refactored legacy SQL reporting queries.",
            ]),
        ],
        education="B.Sc. in Software Engineering, Budapest University of Technology (2021)",
    ),
    ResumeSpec(
        slug="tomas_silva",
        fmt="txt",
        role_group="python_backend",
        name="Tomas Silva",
        title="Junior Python Developer",
        years=2,
        location="Lisbon, Portugal",
        summary="Enthusiastic junior backend engineer with 2 years of experience building Flask and FastAPI endpoints, writing unit tests, and working with PostgreSQL and Docker.",
        skills={"Languages": ["Python", "SQL", "HTML"], "Frameworks": ["FastAPI", "Flask", "Pytest"], "Tools": ["PostgreSQL", "Docker", "Git"]},
        experience=[
            ("Junior Backend Developer | WaveApps", "2024 - Present", [
                "Implemented CRUD REST APIs in FastAPI with Pydantic validation and Pytest coverage.",
                "Assisted senior engineers with Docker Compose local environments and bug fixes.",
            ]),
        ],
        education="B.Sc. in Computer Science, University of Lisbon (2024)",
    ),
    ResumeSpec(
        slug="daniel_park",
        fmt="docx",
        role_group="python_backend",
        name="Daniel Park",
        title="Senior Backend Engineer (Go & Microservices)",
        years=6,
        location="San Francisco, CA",
        summary="Distributed systems engineer with 6 years of experience designing ultra-low-latency backend services in Go, gRPC, PostgreSQL, and Kubernetes.",
        skills={"Languages": ["Go", "SQL", "C++", "Bash"], "Systems": ["gRPC", "REST API", "Kafka", "PostgreSQL", "Redis"], "Cloud": ["Kubernetes", "Docker", "AWS", "Terraform", "Prometheus"]},
        experience=[
            ("Senior Backend Engineer | VelocityStream", "2021 - Present", [
                "Built Go gRPC ingestion gateways sustaining 120K requests/sec with sub-15ms p99 latency.",
                "Operated multi-region Kubernetes clusters and Kafka streams on AWS.",
            ]),
            ("Software Engineer | MetricCore", "2019 - 2021", [
                "Engineered high-concurrency telemetry collectors in Go and PostgreSQL.",
            ]),
        ],
        education="B.S. in Electrical Engineering & CS, UC Berkeley (2019)",
    ),

    # --- Group 2: ML / Data Scientists (6) ---
    ResumeSpec(
        slug="jane_smith",
        fmt="pdf",
        role_group="ml_data",
        name="Jane Smith",
        title="Senior Machine Learning Engineer",
        years=6,
        location="Seattle, WA",
        summary="Senior ML engineer and data scientist with 6 years of experience deploying Python, PyTorch, NLP, LLM/RAG, and recommendation systems into production.",
        skills={"Languages": ["Python", "SQL", "R"], "ML & AI": ["PyTorch", "Scikit-learn", "NLP", "LLM", "RAG", "LangChain", "Hugging Face", "Machine Learning"], "MLOps & Data": ["MLflow", "Docker", "Kubernetes", "Spark", "AWS", "Snowflake"]},
        experience=[
            ("Senior ML Engineer | NorthStar Retail", "2022 - Present", [
                "Built a production RAG assistant using Python, embeddings, and vector databases cutting support triage by 48%.",
                "Deployed churn-prediction models with PyTorch and XGBoost increasing annual retention by 14%.",
            ]),
            ("Data Scientist | Veridian Health", "2020 - 2022", [
                "Trained clinical NLP extraction transformers in PyTorch achieving 93% F1 score.",
                "Standardized MLflow experiment tracking and Dockerized inference APIs.",
            ]),
        ],
        education="M.S. in Data Science, University of Washington (2020)",
    ),
    ResumeSpec(
        slug="rohan_mehta",
        fmt="docx",
        role_group="ml_data",
        name="Rohan Mehta",
        title="Lead Applied AI / NLP Scientist",
        years=7,
        location="New York, NY",
        summary="Applied AI scientist with 7 years of experience in Machine Learning, deep learning, NLP, semantic search, and LLM evaluation pipelines using Python and PyTorch.",
        skills={"Languages": ["Python", "SQL"], "AI & ML": ["Machine Learning", "Deep Learning", "PyTorch", "TensorFlow", "NLP", "LLM", "RAG", "Scikit-learn", "Hugging Face"], "Platforms": ["ChromaDB", "Vector Databases", "FastAPI", "Docker", "AWS", "MLflow"]},
        experience=[
            ("Lead Applied Scientist | LexiMind AI", "2022 - Present", [
                "Architected enterprise hybrid semantic search and RAG pipelines over 2M legal documents.",
                "Fine-tuned open-weight transformer embeddings raising retrieval MRR from 0.61 to 0.87.",
            ]),
            ("Machine Learning Engineer | QuantEdge", "2019 - 2022", [
                "Developed financial sentiment analysis models in Python, PyTorch, and Hugging Face.",
            ]),
        ],
        education="Ph.D. in Machine Learning, Carnegie Mellon University (2019)",
    ),
    ResumeSpec(
        slug="elena_rostova",
        fmt="pdf",
        role_group="ml_data",
        name="Elena Rostova",
        title="Data Scientist",
        years=5,
        location="Boston, MA",
        summary="Data scientist with 5 years of experience translating complex business datasets into predictive Machine Learning models, A/B experiments, and SQL analytics pipelines.",
        skills={"Languages": ["Python", "SQL", "R"], "ML & Stats": ["Machine Learning", "Scikit-learn", "XGBoost", "Pandas", "NumPy", "NLP"], "Data Stack": ["Spark", "Snowflake", "Airflow", "Tableau", "Docker"]},
        experience=[
            ("Senior Data Scientist | CareBridge", "2022 - Present", [
                "Built patient readmission prediction models in Python and Scikit-learn (AUC 0.86).",
                "Designed experimentation frameworks and executive dashboards in Snowflake and Tableau.",
            ]),
            ("Data Scientist | RetailPulse", "2020 - 2022", [
                "Developed demand forecasting models reducing inventory waste by 18%.",
            ]),
        ],
        education="M.S. in Statistics, Boston University (2020)",
    ),
    ResumeSpec(
        slug="kevin_okafor",
        fmt="txt",
        role_group="ml_data",
        name="Kevin Okafor",
        title="Machine Learning Engineer (Computer Vision & MLOps)",
        years=5,
        location="Toronto, Canada",
        summary="ML engineer with 5 years of experience building computer vision and deep learning pipelines, GPU inference services, and automated MLOps workflows in Python and PyTorch.",
        skills={"Languages": ["Python", "C++", "SQL"], "ML": ["Machine Learning", "Deep Learning", "PyTorch", "TensorFlow", "Computer Vision"], "MLOps": ["Docker", "Kubernetes", "MLflow", "FastAPI", "GCP", "AWS"]},
        experience=[
            ("ML Engineer | VisionFleet", "2021 - Present", [
                "Deployed real-time object detection models using PyTorch, ONNX Runtime, and FastAPI.",
                "Managed GPU training clusters on Kubernetes with automated MLflow model registries.",
            ]),
            ("Junior ML Engineer | SnapMetrics", "2020 - 2021", [
                "Built image tagging pipelines and evaluation harnesses in Python.",
            ]),
        ],
        education="M.Sc. in Artificial Intelligence, University of Toronto (2020)",
    ),
    ResumeSpec(
        slug="mei_ling_zhao",
        fmt="docx",
        role_group="ml_data",
        name="Mei-Ling Zhao",
        title="AI Engineer (LLM Applications)",
        years=4,
        location="San Jose, CA",
        summary="AI engineer with 4 years of experience building production LLM applications, RAG chatbots, vector search systems, and evaluation benchmarks in Python.",
        skills={"Languages": ["Python", "TypeScript", "SQL"], "AI Stack": ["LLM", "RAG", "LangChain", "Machine Learning", "NLP", "PyTorch", "Vector Databases", "ChromaDB"], "Backend": ["FastAPI", "Docker", "PostgreSQL", "AWS"]},
        experience=[
            ("AI Engineer | DocuSpark", "2023 - Present", [
                "Shipped multi-document RAG workflows using ChromaDB, semantic embeddings, and FastAPI.",
                "Implemented automated RAG evaluation tracking precision@k, recall@k, and latency.",
            ]),
            ("Software Engineer | InsightIQ", "2021 - 2023", [
                "Built NLP entity extraction APIs and analytics jobs in Python and SQL.",
            ]),
        ],
        education="M.S. in Computer Science, Stanford University (2021)",
    ),
    ResumeSpec(
        slug="omar_hassan",
        fmt="txt",
        role_group="ml_data",
        name="Omar Hassan",
        title="Junior Data Scientist",
        years=2,
        location="Dubai, UAE",
        summary="Early-career data scientist with 2 years of experience in Python data analysis, SQL dashboards, and introductory Machine Learning classification models.",
        skills={"Languages": ["Python", "SQL"], "Data & ML": ["Pandas", "NumPy", "Scikit-learn", "Machine Learning", "Tableau"]},
        experience=[
            ("Junior Data Scientist | GulfCommerce", "2024 - Present", [
                "Built customer segmentation models with Scikit-learn and automated weekly SQL reports.",
            ]),
        ],
        education="B.S. in Data Science, American University of Sharjah (2024)",
    ),

    # --- Group 3: Full Stack Engineers (5) ---
    ResumeSpec(
        slug="priya_nair",
        fmt="docx",
        role_group="fullstack",
        name="Priya Nair",
        title="Senior Full Stack Engineer",
        years=6,
        location="San Jose, CA",
        summary="Full stack engineer with 6 years of experience delivering end-to-end SaaS platforms using Python (Django, FastAPI), React, TypeScript, and PostgreSQL.",
        skills={"Languages": ["Python", "TypeScript", "JavaScript", "SQL"], "Backend": ["Django", "FastAPI", "Celery", "REST API", "PostgreSQL", "Redis"], "Frontend": ["React", "Next.js", "Tailwind CSS", "Redux"], "Cloud": ["AWS", "Docker", "Kubernetes", "GitHub Actions"]},
        experience=[
            ("Senior Full Stack Engineer | OrbitWork", "2022 - Present", [
                "Built real-time collaboration modules with Django Channels, Redis, React, and TypeScript.",
                "Maintained Python REST APIs and automated container builds with Docker and GitHub Actions.",
            ]),
            ("Full Stack Developer | EduSpark Labs", "2019 - 2022", [
                "Developed assessment grading workflows in Python/Celery and accessible React dashboards.",
            ]),
        ],
        education="B.S. in Software Engineering, San Jose State University (2019)",
    ),
    ResumeSpec(
        slug="lucas_meyer",
        fmt="pdf",
        role_group="fullstack",
        name="Lucas Meyer",
        title="Full Stack Engineer (React & Node.js)",
        years=5,
        location="Berlin, Germany",
        summary="Product-minded full stack developer with 5 years of experience building modern web applications in React, Next.js, TypeScript, Node.js, and PostgreSQL.",
        skills={"Languages": ["TypeScript", "JavaScript", "SQL", "HTML", "CSS"], "Frontend": ["React", "Next.js", "Tailwind CSS", "Redux"], "Backend": ["Node.js", "Express", "GraphQL", "PostgreSQL", "Redis", "Docker"]},
        experience=[
            ("Full Stack Engineer | CloudDesk", "2022 - Present", [
                "Built multi-tenant analytics portals using Next.js, React, GraphQL, and PostgreSQL.",
                "Designed reusable UI design systems and Node.js webhook integrations.",
            ]),
            ("Web Developer | MarketMint", "2020 - 2022", [
                "Shipped subscription billing dashboards in React, TypeScript, and Stripe API.",
            ]),
        ],
        education="B.Sc. in Computer Science, TU Berlin (2020)",
    ),
    ResumeSpec(
        slug="aisha_rahman",
        fmt="docx",
        role_group="fullstack",
        name="Aisha Rahman",
        title="Full Stack Engineer (Python & React)",
        years=4,
        location="London, UK",
        summary="Full stack software engineer with 4 years of experience shipping customer-facing web apps using React, TypeScript, Python, FastAPI, and AWS.",
        skills={"Languages": ["Python", "TypeScript", "JavaScript", "SQL"], "Frontend": ["React", "Next.js", "Tailwind CSS", "Jest"], "Backend": ["FastAPI", "Django", "PostgreSQL", "Docker", "AWS"]},
        experience=[
            ("Full Stack Engineer | HealthFlow UK", "2022 - Present", [
                "Delivered appointment booking flows in React/TypeScript backed by FastAPI microservices.",
                "Improved API response speeds by 45% through SQL query optimization.",
            ]),
            ("Software Engineer | BrightLearn", "2021 - 2022", [
                "Maintained Django backend APIs and responsive student portals.",
            ]),
        ],
        education="B.Sc. in Computer Science, King's College London (2021)",
    ),
    ResumeSpec(
        slug="diego_morales",
        fmt="txt",
        role_group="fullstack",
        name="Diego Morales",
        title="Senior Full Stack Engineer",
        years=7,
        location="Austin, TX",
        summary="Senior full stack engineer with 7 years of experience leading React, Node.js, TypeScript, Python, and AWS architecture for B2B SaaS products.",
        skills={"Languages": ["TypeScript", "JavaScript", "Python", "SQL"], "Frontend": ["React", "Next.js", "GraphQL", "Tailwind CSS"], "Backend & Cloud": ["Node.js", "FastAPI", "PostgreSQL", "MongoDB", "Docker", "AWS"]},
        experience=[
            ("Lead Full Stack Engineer | TaskBridge", "2021 - Present", [
                "Architected micro-frontends in React and backend services in Node.js and FastAPI.",
                "Mentored a team of 6 developers and cut deployment cycle time in half.",
            ]),
            ("Full Stack Developer | LoopCRM", "2018 - 2021", [
                "Built customer messaging apps using React, WebSockets, PostgreSQL, and AWS.",
            ]),
        ],
        education="B.S. in Computer Science, UT Dallas (2018)",
    ),
    ResumeSpec(
        slug="hannah_lee",
        fmt="pdf",
        role_group="fullstack",
        name="Hannah Lee",
        title="Full Stack Developer",
        years=3,
        location="Los Angeles, CA",
        summary="Full stack developer with 3 years of experience creating interactive React frontends and Node.js/PostgreSQL REST APIs with Dockerized deployments.",
        skills={"Languages": ["JavaScript", "TypeScript", "SQL"], "Frontend": ["React", "Redux", "Tailwind CSS", "Jest"], "Backend": ["Node.js", "Express", "REST API", "PostgreSQL", "Docker"]},
        experience=[
            ("Full Stack Developer | StudioSync", "2023 - Present", [
                "Built media asset management views in React and Node.js REST APIs.",
                "Wrote automated frontend and API integration tests with Jest.",
            ]),
        ],
        education="B.S. in Computer Science, UCLA (2022)",
    ),

    # --- Group 4: DevOps / Cloud Platform Engineers (5) ---
    ResumeSpec(
        slug="michael_chen",
        fmt="docx",
        role_group="devops",
        name="Michael Chen",
        title="Lead DevOps & Cloud Platform Engineer",
        years=8,
        location="Denver, CO",
        summary="Cloud platform engineer with 8 years of experience automating multi-region AWS infrastructure, Kubernetes (EKS), Terraform IaC, CI/CD, and Python tooling.",
        skills={"Cloud": ["AWS", "GCP", "IAM", "VPC"], "DevOps & IaC": ["Kubernetes", "Terraform", "Docker", "Helm", "Ansible", "CI/CD", "GitHub Actions", "Jenkins"], "Scripting & Obs": ["Python", "Bash", "Go", "Prometheus", "Grafana"]},
        experience=[
            ("Lead DevOps Engineer | Stratos Cloud", "2021 - Present", [
                "Migrated 45 microservices onto Amazon EKS via Terraform modules cutting setup time by 85%.",
                "Authored Python cost-optimization scripts saving $210K/year on AWS infrastructure.",
                "Deployed Prometheus and Grafana SLO alerting lowering MTTR by 45%.",
            ]),
            ("Site Reliability Engineer | HarborPay", "2018 - 2021", [
                "Ran zero-downtime blue/green deployments using Kubernetes, Helm, and Jenkins.",
            ]),
        ],
        education="B.S. in Computer Engineering, CU Boulder (2018)",
        certifications="CKA (Certified Kubernetes Administrator), AWS Solutions Architect Professional",
    ),
    ResumeSpec(
        slug="fatima_al_mansoor",
        fmt="pdf",
        role_group="devops",
        name="Fatima Al-Mansoor",
        title="Senior Cloud / SRE Engineer",
        years=6,
        location="Abu Dhabi, UAE",
        summary="Senior SRE and cloud engineer with 6 years of experience managing AWS and GCP Kubernetes platforms, Terraform automation, CI/CD pipelines, and observability.",
        skills={"Cloud": ["AWS", "GCP"], "Platform": ["Kubernetes", "Terraform", "Docker", "Helm", "CI/CD", "GitHub Actions", "Linux"], "Monitoring & Code": ["Prometheus", "Grafana", "Python", "Bash"]},
        experience=[
            ("Senior SRE | OasisBank Cloud", "2022 - Present", [
                "Maintained 99.99% availability across multi-AZ Kubernetes clusters using Terraform and Argo CD.",
                "Automated compliance scanning and secrets rotation inside GitHub Actions CI/CD.",
            ]),
            ("Cloud Engineer | SkyLink Data", "2019 - 2022", [
                "Provisioned AWS VPCs, RDS, and EKS infrastructure using Terraform and Ansible.",
            ]),
        ],
        education="B.Sc. in Computer Engineering, Khalifa University (2019)",
        certifications="CKA, HashiCorp Terraform Associate",
    ),
    ResumeSpec(
        slug="vikram_desai",
        fmt="txt",
        role_group="devops",
        name="Vikram Desai",
        title="Senior DevOps Engineer",
        years=5,
        location="Pune, India",
        summary="DevOps engineer with 5 years of experience scaling Docker and Kubernetes clusters on AWS, automating Terraform infrastructure, and streamlining Jenkins/GitHub Actions pipelines.",
        skills={"Cloud": ["AWS", "Azure"], "DevOps": ["Kubernetes", "Terraform", "Docker", "Jenkins", "GitHub Actions", "CI/CD", "Ansible"], "Scripting": ["Python", "Bash", "Prometheus", "Grafana", "Linux"]},
        experience=[
            ("Senior DevOps Engineer | FleetOps", "2022 - Present", [
                "Designed reusable Terraform modules and Helm charts for 30+ microservices on AWS EKS.",
                "Reduced release pipeline runtime from 45 minutes to 9 minutes using parallel CI/CD.",
            ]),
            ("DevOps Engineer | SoftBridge", "2020 - 2022", [
                "Configured Prometheus/Grafana alerting and automated backups on AWS RDS.",
            ]),
        ],
        education="B.Tech in Computer Engineering, COEP Pune (2020)",
    ),
    ResumeSpec(
        slug="claire_dubois",
        fmt="docx",
        role_group="devops",
        name="Claire Dubois",
        title="Platform Engineer",
        years=6,
        location="Paris, France",
        summary="Platform engineer with 6 years of experience empowering developer productivity with Kubernetes internal platforms, Terraform, AWS, Go, and GitOps workflows.",
        skills={"Cloud & Infra": ["AWS", "GCP", "Kubernetes", "Terraform", "Docker", "Helm"], "CI/CD & Code": ["CI/CD", "GitHub Actions", "Go", "Python", "Bash", "Prometheus", "Grafana"]},
        experience=[
            ("Staff Platform Engineer | NovaSaaS", "2021 - Present", [
                "Built an internal developer platform on Kubernetes and Terraform reducing onboarding to 15 minutes.",
                "Integrated OpenTelemetry tracing with Grafana Tempo and Prometheus.",
            ]),
            ("Infrastructure Engineer | DataVault", "2019 - 2021", [
                "Managed production Linux fleets, Docker registries, and AWS IAM security baselines.",
            ]),
        ],
        education="M.Sc. in Distributed Systems, École Polytechnique (2019)",
    ),
    ResumeSpec(
        slug="ryan_callahan",
        fmt="txt",
        role_group="devops",
        name="Ryan Callahan",
        title="Cloud Operations Engineer",
        years=3,
        location="Atlanta, GA",
        summary="Cloud operations engineer with 3 years of experience supporting AWS EC2/RDS workloads, Docker containers, Linux servers, and Jenkins CI/CD jobs.",
        skills={"Cloud": ["AWS", "Linux"], "DevOps": ["Docker", "Jenkins", "CI/CD", "Bash", "Terraform"], "Monitoring": ["Grafana", "Prometheus"]},
        experience=[
            ("Cloud Ops Engineer | MetroLogistics", "2023 - Present", [
                "Maintained AWS cloud infrastructure, automated server patching with Bash, and monitored uptime in Grafana.",
            ]),
        ],
        education="B.S. in Information Technology, Georgia State University (2022)",
    ),

    # --- Group 5: Java Backend / Fintech Engineers (5) ---
    ResumeSpec(
        slug="david_kim",
        fmt="txt",
        role_group="java_backend",
        name="David Kim",
        title="Senior Java Backend Engineer",
        years=5,
        location="New York, NY",
        summary="Java backend engineer with 5 years of experience building high-throughput fintech microservices using Java 21, Spring Boot, Apache Kafka, PostgreSQL, and AWS.",
        skills={"Languages": ["Java", "Kotlin", "SQL"], "Frameworks": ["Spring Boot", "Spring Security", "Hibernate", "JUnit"], "Data & Cloud": ["Kafka", "PostgreSQL", "MySQL", "Redis", "Docker", "Kubernetes", "AWS"]},
        experience=[
            ("Senior Java Engineer | MetroBank Digital", "2022 - Present", [
                "Developed double-entry ledger microservices in Java and Spring Boot handling 1,200 TPS.",
                "Implemented idempotent Kafka consumers eliminating duplicate settlement events.",
                "Raised unit and integration test coverage to 90% with JUnit 5 and Testcontainers.",
            ]),
            ("Software Engineer | LedgerCore", "2020 - 2022", [
                "Built REST APIs with Spring Security/JWT and tuned MySQL reporting queries.",
            ]),
        ],
        education="B.S. in Computer Science, New York University (2020)",
    ),
    ResumeSpec(
        slug="karthik_rao",
        fmt="pdf",
        role_group="java_backend",
        name="Karthik Rao",
        title="Lead Java Microservices Architect",
        years=8,
        location="Hyderabad, India",
        summary="Lead Java backend architect with 8 years of experience designing scalable banking and payments platforms using Java, Spring Boot, Kafka, PostgreSQL, and Kubernetes.",
        skills={"Languages": ["Java", "SQL", "Kotlin"], "Backend": ["Spring Boot", "Spring Security", "Hibernate", "REST API", "Kafka", "JUnit"], "Infrastructure": ["PostgreSQL", "Redis", "Docker", "Kubernetes", "AWS", "Jenkins"]},
        experience=[
            ("Lead Java Engineer | FinServe Global", "2021 - Present", [
                "Architected real-time UPI/ACH payment switch in Java 21, Spring Boot, and Apache Kafka.",
                "Designed distributed tracing and circuit-breaker resilience across 25 microservices.",
            ]),
            ("Senior Software Engineer | PayMatrix", "2018 - 2021", [
                "Scaled Spring Boot settlement APIs deployed on Kubernetes with PostgreSQL partitioning.",
            ]),
        ],
        education="B.Tech in Computer Science, IIIT Hyderabad (2018)",
    ),
    ResumeSpec(
        slug="sara_lindqvist",
        fmt="docx",
        role_group="java_backend",
        name="Sara Lindqvist",
        title="Java Backend Developer",
        years=4,
        location="Stockholm, Sweden",
        summary="Backend engineer with 4 years of experience creating resilient REST services and event-driven consumers with Java, Spring Boot, Kafka, PostgreSQL, and Docker.",
        skills={"Languages": ["Java", "SQL"], "Frameworks": ["Spring Boot", "Hibernate", "JUnit", "REST API"], "Messaging & DB": ["Kafka", "PostgreSQL", "Redis", "Docker", "AWS"]},
        experience=[
            ("Java Developer | NordicPay", "2022 - Present", [
                "Built fraud screening APIs in Spring Boot integrating Kafka risk event streams.",
                "Automated CI/CD builds with Maven, Docker, and GitHub Actions.",
            ]),
            ("Associate Developer | BankFlow", "2021 - 2022", [
                "Maintained PostgreSQL migrations and Java batch reconciliation jobs.",
            ]),
        ],
        education="M.Sc. in Computer Science, KTH Royal Institute of Technology (2021)",
    ),
    ResumeSpec(
        slug="aditya_verma",
        fmt="pdf",
        role_group="java_backend",
        name="Aditya Verma",
        title="Software Engineer (Java & Spring Boot)",
        years=3,
        location="Noida, India",
        summary="Java developer with 3 years of experience building REST APIs, database schemas, and Kafka integrations using Java 17, Spring Boot, MySQL, and Docker.",
        skills={"Languages": ["Java", "SQL"], "Frameworks": ["Spring Boot", "Hibernate", "JUnit"], "Data & Tools": ["Kafka", "MySQL", "PostgreSQL", "Docker", "Git"]},
        experience=[
            ("Software Engineer | CredAxis", "2023 - Present", [
                "Developed loan origination microservices in Java, Spring Boot, and PostgreSQL.",
                "Wrote comprehensive JUnit tests and integrated Kafka notification topics.",
            ]),
        ],
        education="B.Tech in IT, DTU Delhi (2022)",
    ),
    ResumeSpec(
        slug="giulia_ferrari",
        fmt="docx",
        role_group="java_backend",
        name="Giulia Ferrari",
        title="Senior Java Enterprise Engineer",
        years=7,
        location="Milan, Italy",
        summary="Enterprise Java engineer with 7 years of experience modernizing legacy core banking software into Spring Boot, Kafka, Redis, and Dockerized cloud services.",
        skills={"Languages": ["Java", "SQL"], "Enterprise": ["Spring Boot", "Spring Security", "Hibernate", "Kafka", "PostgreSQL", "Redis", "Kubernetes", "Jenkins"]},
        experience=[
            ("Senior Java Engineer | BancaNova", "2020 - Present", [
                "Led strangler-fig migration from monolith to Spring Boot + Kafka event-driven services.",
                "Optimized transaction throughput by 3x with Redis caching and JPA query tuning.",
            ]),
            ("Java Developer | SolvIT", "2018 - 2020", [
                "Delivered B2B invoicing APIs and automated regression suites using JUnit.",
            ]),
        ],
        education="M.Sc. in Computer Engineering, Politecnico di Milano (2018)",
    ),

    # --- Group 6: Frontend / Product / QA (5) ---
    ResumeSpec(
        slug="arjun_patel",
        fmt="pdf",
        role_group="other",
        name="Arjun Patel",
        title="Senior Frontend Engineer",
        years=5,
        location="Bengaluru, India",
        summary="Frontend engineer with 5 years of experience crafting accessible, high-performance web interfaces in React, TypeScript, Next.js, GraphQL, and Tailwind CSS.",
        skills={"Languages": ["TypeScript", "JavaScript", "HTML", "CSS"], "Frontend": ["React", "Next.js", "Redux", "Tailwind CSS", "GraphQL", "Jest", "Cypress"]},
        experience=[
            ("Senior Frontend Engineer | PixelForge", "2022 - Present", [
                "Led migration to Next.js App Router lifting Lighthouse performance score from 64 to 96.",
                "Created an accessible component library adopted across 6 internal product teams.",
            ]),
            ("Frontend Developer | CartWave", "2020 - 2022", [
                "Built checkout flows in React and TypeScript serving 250K monthly users.",
            ]),
        ],
        education="B.Tech in Information Technology, NIT Surathkal (2020)",
    ),
    ResumeSpec(
        slug="chloe_bennett",
        fmt="txt",
        role_group="other",
        name="Chloe Bennett",
        title="Frontend Engineer (React & Design Systems)",
        years=4,
        location="Seattle, WA",
        summary="UI engineer with 4 years of experience creating polished design systems, dashboards, and responsive SPAs using React, TypeScript, Tailwind CSS, and Cypress.",
        skills={"Languages": ["TypeScript", "JavaScript", "HTML", "CSS"], "Frontend": ["React", "Next.js", "Tailwind CSS", "Jest", "Cypress", "Figma"]},
        experience=[
            ("Frontend Engineer | CanvasCloud", "2022 - Present", [
                "Engineered dark/light themeable design system components in React, TypeScript, and Storybook.",
            ]),
            ("UI Developer | BrightWeb", "2021 - 2022", [
                "Implemented analytics widgets and WCAG AA accessibility compliance.",
            ]),
        ],
        education="B.S. in Human-Computer Interaction, University of Washington (2021)",
    ),
    ResumeSpec(
        slug="sofia_garcia",
        fmt="docx",
        role_group="other",
        name="Sofia Garcia",
        title="Senior Product Manager",
        years=6,
        location="Chicago, IL",
        summary="Data-driven product manager with 6 years of experience launching B2B SaaS workflows, leading discovery sprints, defining OKRs, and analyzing KPI funnels in SQL.",
        skills={"Product": ["Product Management", "Roadmapping", "Agile", "Scrum", "Jira", "OKRs", "SQL", "A/B Testing"], "Tools": ["Amplitude", "Mixpanel", "Looker", "Figma"]},
        experience=[
            ("Senior Product Manager | BeaconCRM", "2022 - Present", [
                "Owned automation roadmap generating $3.4M in incremental ARR.",
                "Shipped self-serve onboarding improving activation rates by 22%.",
            ]),
            ("Product Manager | MetricFlow", "2019 - 2022", [
                "Launched executive analytics dashboards used by 80% of enterprise customers.",
            ]),
        ],
        education="B.A. in Economics, Northwestern University (2018)",
    ),
    ResumeSpec(
        slug="nathan_brooks",
        fmt="pdf",
        role_group="other",
        name="Nathan Brooks",
        title="Technical Product Manager",
        years=5,
        location="Austin, TX",
        summary="Technical product manager with 5 years of experience partnering with platform and AI engineering teams on developer APIs, Agile roadmaps, and SQL metrics.",
        skills={"Product": ["Product Management", "Roadmapping", "Agile", "Jira", "OKRs", "SQL", "REST API", "A/B Testing"]},
        experience=[
            ("Technical PM | ApiForge", "2022 - Present", [
                "Managed developer portal and webhook API roadmap for 12,000 active developers.",
            ]),
            ("Associate PM | CloudLedger", "2020 - 2022", [
                "Translated customer feedback into sprint backlogs and adoption dashboards.",
            ]),
        ],
        education="B.S. in Industrial Engineering, Georgia Tech (2019)",
    ),
    ResumeSpec(
        slug="emily_brooks",
        fmt="txt",
        role_group="other",
        name="Emily Brooks",
        title="Senior QA Automation Engineer",
        years=4,
        location="Boston, MA",
        summary="QA automation engineer with 4 years of experience designing end-to-end UI, API, and regression test suites using Python, Playwright, Selenium, and Pytest.",
        skills={"Languages": ["Python", "JavaScript", "SQL"], "Testing & QA": ["Playwright", "Selenium", "Pytest", "API Testing", "Postman", "CI/CD", "GitHub Actions", "Jira", "Docker"]},
        experience=[
            ("Senior QA Automation Engineer | HarborCloud", "2023 - Present", [
                "Engineered a Python and Pytest API testing framework covering 280+ REST endpoints.",
                "Migrated UI regression suites from Selenium to Playwright cutting CI time by 55%.",
            ]),
            ("QA Engineer | CivicTech Solutions", "2021 - 2023", [
                "Automated smoke tests and Postman collections integrated into GitHub Actions pull requests.",
            ]),
        ],
        education="B.S. in Information Systems, Northeastern University (2021)",
    ),
]


JOB_DESCRIPTIONS: list[dict[str, object]] = [
    {
        "id": "jd_senior_python_backend",
        "title": "Senior Python Backend Engineer",
        "filename": "jd_senior_python_backend.txt",
        "must_have_skills": ["Python", "FastAPI"],
        "min_experience_years": 5,
        "text": """Senior Python Backend Engineer
Requirements:
- 5+ years of backend software engineering experience.
- Strong proficiency in Python, FastAPI or Django, and designing scalable REST APIs.
- Experience with PostgreSQL, Redis, Docker, and cloud deployment on AWS.
- Familiarity with asynchronous workers, Kafka/RabbitMQ, and automated Pytest CI/CD.

Responsibilities:
- Architect high-availability Python microservices and data ingestion pipelines.
- Optimize API latency, database indexing, and observability.
- Mentor junior engineers and uphold clean code and testing standards.""",
        "relevant_candidates": ["John Doe", "Ananya Sharma", "Marcus Wright", "Priya Nair"],
    },
    {
        "id": "jd_ml_data_scientist",
        "title": "Senior Machine Learning / AI Scientist",
        "filename": "jd_ml_data_scientist.txt",
        "must_have_skills": ["Python", "Machine Learning"],
        "min_experience_years": 4,
        "text": """Senior Machine Learning / AI Scientist
Requirements:
- 4+ years of hands-on Machine Learning and Data Science experience.
- Expertise in Python, PyTorch, NLP, LLM/RAG architectures, and Scikit-learn.
- Experience deploying ML models with MLflow, Docker, FastAPI, or vector databases (ChromaDB).
- Strong SQL and experimentation background.

Responsibilities:
- Build semantic search, RAG, and predictive modeling pipelines in production.
- Track model accuracy, retrieval precision, and inference latency.
- Partner with backend teams to ship scalable AI services.""",
        "relevant_candidates": ["Jane Smith", "Rohan Mehta", "Elena Rostova", "Kevin Okafor", "Mei-Ling Zhao"],
    },
    {
        "id": "jd_fullstack_engineer",
        "title": "Full Stack Engineer (React & Backend)",
        "filename": "jd_fullstack_engineer.txt",
        "must_have_skills": ["React", "TypeScript"],
        "min_experience_years": 3,
        "text": """Full Stack Engineer
Requirements:
- 3+ years of full stack web development experience.
- Proficiency with React, TypeScript, Next.js, and responsive UI styling (Tailwind CSS).
- Backend API experience using Python (FastAPI/Django) or Node.js with PostgreSQL.
- Familiarity with Docker, REST/GraphQL APIs, and automated testing.

Responsibilities:
- Build end-to-end customer-facing SaaS features from database schema to polished UI.
- Collaborate with product managers and designers to iterate quickly on user feedback.""",
        "relevant_candidates": ["Priya Nair", "Lucas Meyer", "Aisha Rahman", "Diego Morales", "Hannah Lee"],
    },
    {
        "id": "jd_devops_cloud_engineer",
        "title": "Lead DevOps / Cloud Platform Engineer",
        "filename": "jd_devops_cloud_engineer.txt",
        "must_have_skills": ["Kubernetes", "Terraform", "AWS"],
        "min_experience_years": 5,
        "text": """Lead DevOps / Cloud Platform Engineer
Requirements:
- 5+ years of DevOps, SRE, or Cloud Infrastructure experience.
- Deep expertise with Kubernetes, Terraform, Docker, and AWS (EKS, IAM, VPC).
- Strong CI/CD automation using GitHub Actions or Jenkins, plus Helm and Linux.
- Experience with Prometheus, Grafana observability, and Python/Bash scripting.

Responsibilities:
- Automate multi-region cloud infrastructure and container orchestration.
- Improve deployment speed, reliability, security compliance, and cloud cost efficiency.""",
        "relevant_candidates": ["Michael Chen", "Fatima Al-Mansoor", "Vikram Desai", "Claire Dubois"],
    },
    {
        "id": "jd_java_fintech_backend",
        "title": "Java Backend Engineer (Fintech)",
        "filename": "jd_java_fintech_backend.txt",
        "must_have_skills": ["Java", "Spring Boot", "Kafka"],
        "min_experience_years": 3,
        "text": """Java Backend Engineer (Fintech)
Requirements:
- 3+ years of production Java backend development experience.
- Expertise in Spring Boot, Spring Security, Hibernate, and REST microservices.
- Experience with Apache Kafka event streaming, PostgreSQL/MySQL, and Redis.
- Familiarity with JUnit testing, Docker, and Kubernetes deployments.

Responsibilities:
- Build reliable, high-throughput payment and ledger microservices.
- Ensure idempotency, transactional consistency, and automated integration testing.""",
        "relevant_candidates": ["David Kim", "Karthik Rao", "Sara Lindqvist", "Aditya Verma", "Giulia Ferrari"],
    },
    {
        "id": "jd_qa_automation_engineer",
        "title": "QA Automation Engineer (Python)",
        "filename": "jd_qa_automation_engineer.txt",
        "must_have_skills": ["Python", "Pytest"],
        "min_experience_years": 2,
        "text": """QA Automation Engineer
Requirements:
- 2+ years of software QA automation experience.
- Strong scripting in Python and experience with Pytest, Playwright, or Selenium.
- Experience in API testing (Postman/REST), CI/CD integration (GitHub Actions), and Jira.
- Understanding of regression testing, Docker, and SQL verification.

Responsibilities:
- Design and maintain reliable end-to-end UI and REST API automation suites.
- Reduce flaky tests and speed up continuous integration feedback loops.""",
        "relevant_candidates": ["Emily Brooks"],
    },
]


def generate_all() -> tuple[list[Path], list[Path]]:
    RESUMES_DIR.mkdir(parents=True, exist_ok=True)
    JDS_DIR.mkdir(parents=True, exist_ok=True)

    resume_paths: list[Path] = []
    for spec in RESUMES:
        out_path = RESUMES_DIR / f"resume_{spec.slug}.{spec.fmt}"
        if spec.fmt == "pdf":
            write_pdf_resume(out_path, spec)
        elif spec.fmt == "docx":
            write_docx_resume(out_path, spec)
        else:
            write_txt_resume(out_path, spec)
        resume_paths.append(out_path)

    jd_paths: list[Path] = []
    ground_truth: list[dict[str, object]] = []
    for jd in JOB_DESCRIPTIONS:
        jd_path = JDS_DIR / str(jd["filename"])
        jd_path.write_text(str(jd["text"]).strip() + "\n", encoding="utf-8")
        jd_paths.append(jd_path)
        ground_truth.append(
            {
                "id": jd["id"],
                "title": jd["title"],
                "filepath": str(jd_path.relative_to(ROOT_DIR)).replace("\\", "/"),
                "must_have_skills": jd["must_have_skills"],
                "min_experience_years": jd["min_experience_years"],
                "relevant_candidates": jd["relevant_candidates"],
            }
        )

    gt_path = JDS_DIR / "ground_truth.json"
    gt_path.write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")
    return resume_paths, jd_paths


if __name__ == "__main__":
    resumes, jds = generate_all()
    counts = {"pdf": 0, "docx": 0, "txt": 0}
    for p in resumes:
        counts[p.suffix.lstrip(".")] += 1
    print(f"Generated {len(resumes)} resumes in {RESUMES_DIR} ({counts})")
    print(f"Generated {len(jds)} job descriptions + ground_truth.json in {JDS_DIR}")

