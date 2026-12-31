"""Part A: RAG pipeline for resume parsing, section-aware chunking, metadata extraction,
pluggable embeddings, and persistent ChromaDB vector storage.

Reuses Milestone 1's file system tools (``llm-file-assistant/fs_tools.py``) to load
and extract text from PDF, DOCX, and TXT resumes.

CLI Usage:
    python resume_rag.py --build
    python resume_rag.py --build --embedder chroma
    python resume_rag.py --stats
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent
MILESTONE_1_DIR = PROJECT_DIR.parent / "llm-file-assistant"
if MILESTONE_1_DIR.exists() and str(MILESTONE_1_DIR) not in sys.path:
    sys.path.insert(0, str(MILESTONE_1_DIR))

try:
    from fs_tools import SUPPORTED_EXTENSIONS, list_files, read_file
except ImportError as exc:  # pragma: no cover - environment check
    raise ImportError(
        "Could not import 'fs_tools' from Milestone 1 (../llm-file-assistant/fs_tools.py). "
        "Ensure both milestone directories sit side by side."
    ) from exc

load_dotenv(PROJECT_DIR / ".env")

DEFAULT_RESUMES_DIR = PROJECT_DIR / "resumes"
DEFAULT_CHROMA_DIR = PROJECT_DIR / os.getenv("CHROMA_DB_DIR", "chroma_db")
DEFAULT_COLLECTION = os.getenv("CHROMA_COLLECTION", "resumes_rag")

# Canonical skills taxonomy for deterministic extraction & hybrid keyword matching
SKILL_TAXONOMY: dict[str, list[str]] = {
    "Python": ["python"],
    "Java": ["java"],
    "Kotlin": ["kotlin"],
    "Go": ["golang", "go"],
    "C++": ["c++"],
    "JavaScript": ["javascript", "es2023"],
    "TypeScript": ["typescript"],
    "SQL": ["sql"],
    "R": [" r,"],
    "Bash": ["bash", "shell scripting"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
    "FastAPI": ["fastapi"],
    "Django": ["django"],
    "Flask": ["flask"],
    "Celery": ["celery"],
    "SQLAlchemy": ["sqlalchemy"],
    "Spring Boot": ["spring boot"],
    "Spring Security": ["spring security"],
    "Hibernate": ["hibernate", "jpa"],
    "Node.js": ["node.js", "nodejs"],
    "Express": ["express"],
    "React": ["react", "react 19"],
    "Next.js": ["next.js", "nextjs"],
    "Redux": ["redux"],
    "Tailwind CSS": ["tailwind css", "tailwind"],
    "GraphQL": ["graphql"],
    "REST API": ["rest api", "rest apis", "restful", "rest endpoints", "rest services"],
    "gRPC": ["grpc"],
    "Machine Learning": ["machine learning", "ml engineer", "ml models", "predictive modeling"],
    "Deep Learning": ["deep learning"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "Scikit-learn": ["scikit-learn", "sklearn"],
    "XGBoost": ["xgboost"],
    "NLP": ["nlp", "natural language processing"],
    "Computer Vision": ["computer vision", "object detection"],
    "LLM": ["llm", "llms", "large language model"],
    "RAG": ["rag", "retrieval augmented", "retrieval-augmented"],
    "LangChain": ["langchain"],
    "Hugging Face": ["hugging face", "transformers"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Spark": ["apache spark", "spark"],
    "Airflow": ["airflow", "apache airflow"],
    "Snowflake": ["snowflake"],
    "Tableau": ["tableau"],
    "MLflow": ["mlflow"],
    "ChromaDB": ["chromadb", "chroma"],
    "Vector Databases": ["vector database", "vector databases", "vector search", "pinecone", "weaviate"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb"],
    "Redis": ["redis"],
    "Kafka": ["kafka", "apache kafka"],
    "RabbitMQ": ["rabbitmq"],
    "AWS": ["aws", "amazon eks", "ec2", "ecs", "rds", "s3"],
    "GCP": ["gcp", "google cloud"],
    "Azure": ["azure"],
    "Docker": ["docker", "containerized", "container"],
    "Kubernetes": ["kubernetes", "eks", "k8s"],
    "Terraform": ["terraform"],
    "Helm": ["helm"],
    "Ansible": ["ansible"],
    "Linux": ["linux"],
    "CI/CD": ["ci/cd"],
    "GitHub Actions": ["github actions"],
    "Jenkins": ["jenkins"],
    "Prometheus": ["prometheus"],
    "Grafana": ["grafana"],
    "Pytest": ["pytest"],
    "Playwright": ["playwright"],
    "Selenium": ["selenium"],
    "API Testing": ["api testing", "api test"],
    "Postman": ["postman"],
    "JUnit": ["junit"],
    "Jest": ["jest"],
    "Cypress": ["cypress"],
    "Jira": ["jira"],
    "Product Management": ["product manager", "product management"],
    "Roadmapping": ["roadmap", "roadmapping"],
    "Agile": ["agile"],
    "Scrum": ["scrum"],
    "OKRs": ["okrs", "okr"],
    "A/B Testing": ["a/b testing", "a/b experiments"],
    "Figma": ["figma"],
    "Git": ["git"],
}

SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Summary", re.compile(r"^(?:professional\s+summary|summary|profile|objective)\s*:?$", re.I)),
    ("Skills", re.compile(r"^(?:technical\s+skills|skills|core\s+competencies|tech\s+stack)\s*:?$", re.I)),
    ("Experience", re.compile(r"^(?:work\s+experience|professional\s+experience|experience|employment)\s*:?$", re.I)),
    ("Projects", re.compile(r"^(?:projects|key\s+projects|notable\s+projects)\s*:?$", re.I)),
    ("Education", re.compile(r"^(?:education|academic\s+background)\s*:?$", re.I)),
    ("Certifications", re.compile(r"^(?:certifications|certificates|licenses)\s*:?$", re.I)),
]


@dataclass
class ResumeChunk:
    chunk_id: str
    text: str
    section: str
    chunk_index: int
    metadata: dict[str, Any]


class BaseEmbedder(Protocol):
    """Protocol for pluggable dense text embedding backends."""

    name: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class ChromaDefaultEmbedder:
    """Uses ChromaDB's built-in local ONNX all-MiniLM-L6-v2 embedder (no API key needed)."""

    name = "chroma-minilm-l6-v2"

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self._fn = DefaultEmbeddingFunction()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._fn(texts)
        return [list(map(float, vec)) for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class OpenAICompatibleEmbedder:
    """Generates embeddings using OpenAI or Gemini's OpenAI-compatible embeddings API."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        label: str | None = None,
    ) -> None:
        from openai import OpenAI

        self.model = model
        self.name = label or f"openai:{model}"
        self._client = OpenAI(api_key=api_key, base_url=base_url)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        response = self._client.embeddings.create(model=self.model, input=texts)
        return [item.embedding for item in response.data]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class HuggingFaceEmbedder:
    """Optional local embeddings using sentence-transformers."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ImportError(
                "sentence-transformers is not installed. Run: pip install sentence-transformers"
            ) from exc

        self.model_name = model_name
        self.name = f"hf:{model_name}"
        self._model = SentenceTransformer(model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vecs = self._model.encode(texts, normalize_embeddings=True)
        return [vec.tolist() for vec in vecs]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class TfidfSvdEmbedder:
    """Fast zero-download scikit-learn TF-IDF (+ optional SVD) embedder baseline."""

    name = "sklearn-tfidf-svd"

    def __init__(self, n_components: int = 128) -> None:
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.preprocessing import normalize

        self._normalize = normalize
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
        self._n_components = n_components
        self._svd_cls = TruncatedSVD
        self._svd: Any | None = None
        self._fitted = False

    def fit(self, texts: list[str]) -> None:
        matrix = self._vectorizer.fit_transform(texts)
        max_dims = min(self._n_components, matrix.shape[0] - 1, matrix.shape[1] - 1)
        if max_dims >= 2:
            self._svd = self._svd_cls(n_components=max_dims, random_state=42)
            self._svd.fit(matrix)
        else:
            self._svd = None
        self._fitted = True

    def _transform(self, texts: list[str]) -> list[list[float]]:
        if not self._fitted:
            self.fit(texts)
        matrix = self._vectorizer.transform(texts)
        dense = self._svd.transform(matrix) if self._svd is not None else matrix.toarray()
        normed = self._normalize(dense, norm="l2")
        return normed.astype(np.float32).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not self._fitted:
            self.fit(texts)
        return self._transform(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._transform([text])[0]


def build_embedder(provider: str = "auto") -> BaseEmbedder:
    """Instantiate the requested embedding backend."""
    selected = provider.lower().strip()
    if selected == "auto":
        env_choice = os.getenv("EMBEDDING_PROVIDER", "chroma").lower().strip()
        selected = env_choice or "chroma"

    if selected == "chroma":
        return ChromaDefaultEmbedder()
    if selected == "openai":
        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise ValueError("OPENAI_API_KEY is required when embedder='openai'.")
        return OpenAICompatibleEmbedder(
            api_key=key,
            model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
            label="openai-text-embedding-3-small",
        )
    if selected == "gemini":
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise ValueError("GEMINI_API_KEY is required when embedder='gemini'.")
        model = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
        return OpenAICompatibleEmbedder(
            api_key=key,
            model=model,
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            label=f"gemini:{model}",
        )
    if selected == "huggingface":
        return HuggingFaceEmbedder(os.getenv("HF_EMBEDDING_MODEL", "all-MiniLM-L6-v2"))
    if selected == "tfidf":
        return TfidfSvdEmbedder()

    raise ValueError(
        f"Unsupported embedding provider '{provider}'. "
        "Choose from: auto, chroma, openai, gemini, huggingface, tfidf."
    )


def _match_skill_alias(text_lower: str, alias: str) -> bool:
    """Match a skill alias cleanly without false substring hits (e.g., 'Go' in 'Google')."""
    if alias == "go":
        return bool(re.search(r"(?<![a-zA-Z0-9])go(?![a-zA-Z0-9])", text_lower)) and bool(
            re.search(r"\b(?:go|golang)\b", text_lower)
        )
    if alias == " r,":
        return bool(re.search(r"(?:,\s*r\b|\blanguages:\s*[^\n]*\br\b)", text_lower))
    if alias in {"java", "css", "html", "sql", "aws", "gcp", "rag", "llm", "nlp", "git"}:
        return bool(re.search(rf"(?<![a-zA-Z0-9+#]){re.escape(alias)}(?![a-zA-Z0-9+#])", text_lower))
    if alias == "c++":
        return "c++" in text_lower
    return bool(re.search(rf"(?<![a-zA-Z0-9]){re.escape(alias)}(?![a-zA-Z0-9])", text_lower))


def extract_skills(text: str) -> list[str]:
    """Extract canonical technical & product skills found in ``text``."""
    text_lower = text.lower()
    found: list[str] = []
    for canonical, aliases in SKILL_TAXONOMY.items():
        if canonical == "Go":
            # Avoid false positives from English verb "go"
            if re.search(r"\b(golang|go\s+grpc|in\s+go\b|languages?:[^\n]*\bgo\b|\bgo\s*,)", text_lower):
                found.append(canonical)
            continue
        if canonical == "R":
            if re.search(r"(?:languages?:[^\n]*(?:,\s*r\b|\br\s*,)|sql,\s*r\b)", text_lower):
                found.append(canonical)
            continue
        if any(_match_skill_alias(text_lower, alias) for alias in aliases):
            found.append(canonical)
    return sorted(found)


def _detect_section(line: str) -> str | None:
    cleaned = line.strip().strip("#").strip()
    if not cleaned or len(cleaned) > 45:
        return None
    for section_name, pattern in SECTION_PATTERNS:
        if pattern.match(cleaned):
            return section_name
    return None


def _rejoin_wrapped_lines(content: str) -> list[str]:
    raw_lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    lines: list[str] = []
    for ln in raw_lines:
        is_heading = _detect_section(ln) is not None
        if (
            lines
            and lines[-1].startswith(("-", "*"))
            and not ln.startswith(("-", "*"))
            and not is_heading
            and "|" not in ln
            and ":" not in ln[:22]
        ):
            lines[-1] = f"{lines[-1]} {ln}"
        else:
            lines.append(ln)
    return lines


def parse_sections(content: str) -> dict[str, str]:
    """Split resume text into labeled sections while preserving order."""
    lines = _rejoin_wrapped_lines(content)
    sections: dict[str, list[str]] = {"Header": []}
    current = "Header"
    for line in lines:
        detected = _detect_section(line)
        if detected:
            current = detected
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)

    # Milestone 1's _read_docx appends table rows after paragraphs; route skill
    # table rows (e.g. "Category | Skills" / "Languages | Python, SQL") back to Skills.
    if "Education" in sections and any("|" in ln for ln in sections["Education"]):
        edu_clean: list[str] = []
        moved_skills: list[str] = []
        in_table = False
        for ln in sections["Education"]:
            if re.match(r"^category\s*\|\s*skills?$", ln.strip(), re.I):
                in_table = True
                continue
            if in_table and "|" in ln:
                moved_skills.append(ln)
            else:
                edu_clean.append(ln)
        if moved_skills:
            sections["Education"] = edu_clean
            sections.setdefault("Skills", []).extend(moved_skills)

    return {
        name: "\n".join(buf).strip()
        for name, buf in sections.items()
        if any(s.strip() for s in buf)
    }


def _extract_experience_years(content: str) -> float:
    """Extract total years of experience from explicit mentions or date ranges."""
    explicit_matches = re.findall(
        r"(?:experience:\s*|with\s+)(\d+(?:\.\d+)?)\+?\s*years?",
        content,
        flags=re.IGNORECASE,
    )
    if explicit_matches:
        return float(max(float(x) for x in explicit_matches))

    # Fallback: span from earliest job start year to latest/current year
    years = [int(y) for y in re.findall(r"\b(20\d{2}|199\d)\b", content)]
    if years:
        current_year = 2026
        end = current_year if re.search(r"\bpresent\b|\bcurrent\b", content, re.I) else max(years)
        span = max(0, end - min(years))
        if span <= 30:
            return float(span)
    return 0.0


def _infer_degree_level(education_text: str) -> str:
    edu = education_text.lower()
    if any(tok in edu for tok in ("ph.d", "phd", "doctorate")):
        return "PhD"
    if any(tok in edu for tok in ("m.s.", "m.sc", "m.tech", "master", "mba")):
        return "Masters"
    if any(tok in edu for tok in ("b.s.", "b.sc", "b.tech", "b.a.", "bachelor")):
        return "Bachelors"
    return "Other"


def extract_metadata(content: str, resume_path: str) -> dict[str, Any]:
    """Extract structured candidate metadata from resume text."""
    sections = parse_sections(content)
    header_lines = [ln.strip() for ln in sections.get("Header", "").splitlines() if ln.strip()]

    name = header_lines[0] if header_lines else Path(resume_path).stem.replace("resume_", "").replace("_", " ").title()
    title = header_lines[1] if len(header_lines) > 1 else ""

    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", content)
    email = email_match.group(0) if email_match else ""

    loc_match = re.search(r"Location:\s*([^|\n]+)", content, re.IGNORECASE)
    location = loc_match.group(1).strip() if loc_match else ""

    skills = extract_skills(content)
    experience_years = _extract_experience_years(content)
    education = sections.get("Education", "").replace("\n", " ").strip()
    degree_level = _infer_degree_level(education)

    return {
        "candidate_name": name,
        "title": title,
        "email": email,
        "location": location,
        "resume_path": resume_path.replace("\\", "/"),
        "skills": ", ".join(skills),
        "skill_count": len(skills),
        "experience_years": experience_years,
        "education": education[:300],
        "degree_level": degree_level,
    }


def chunk_resume_by_section(
    content: str,
    resume_path: str,
    metadata: dict[str, Any] | None = None,
    max_chunk_chars: int = 900,
    overlap_chars: int = 120,
) -> list[ResumeChunk]:
    """Split a resume into section-preserving chunks with sliding overlap for long sections."""
    meta = metadata or extract_metadata(content, resume_path)
    sections = parse_sections(content)
    stem = Path(resume_path).stem
    chunks: list[ResumeChunk] = []
    chunk_idx = 0

    for section_name, section_text in sections.items():
        if not section_text.strip():
            continue
        if section_name == "Header" and len(section_text) < 120 and "Summary" in sections:
            # Keep name/role context attached to the Summary chunk instead of a tiny isolated chunk
            continue

        prefix = f"Candidate: {meta['candidate_name']} ({meta['title']})\nSection: {section_name}\n"
        if section_name == "Summary" and sections.get("Header"):
            enriched_text = f"{prefix}{section_text}"
        else:
            enriched_text = f"{prefix}{section_text}"

        if len(enriched_text) <= max_chunk_chars:
            chunk_meta = dict(meta)
            chunk_meta["section"] = section_name
            chunk_meta["chunk_index"] = chunk_idx
            chunks.append(
                ResumeChunk(
                    chunk_id=f"{stem}::chunk_{chunk_idx}",
                    text=enriched_text,
                    section=section_name,
                    chunk_index=chunk_idx,
                    metadata=chunk_meta,
                )
            )
            chunk_idx += 1
            continue

        # Sliding window inside oversized sections while preserving the section header
        body = section_text
        step = max(200, max_chunk_chars - len(prefix) - overlap_chars)
        start = 0
        while start < len(body):
            piece = body[start : start + (max_chunk_chars - len(prefix))].strip()
            if piece:
                chunk_meta = dict(meta)
                chunk_meta["section"] = section_name
                chunk_meta["chunk_index"] = chunk_idx
                chunks.append(
                    ResumeChunk(
                        chunk_id=f"{stem}::chunk_{chunk_idx}",
                        text=f"{prefix}{piece}",
                        section=section_name,
                        chunk_index=chunk_idx,
                        metadata=chunk_meta,
                    )
                )
                chunk_idx += 1
            if start + (max_chunk_chars - len(prefix)) >= len(body):
                break
            start += step

    return chunks


class ResumeRAGPipeline:
    """End-to-end RAG ingestion & ChromaDB vector retrieval pipeline for resumes."""

    def __init__(
        self,
        resumes_dir: str | Path = DEFAULT_RESUMES_DIR,
        chroma_dir: str | Path = DEFAULT_CHROMA_DIR,
        collection_name: str = DEFAULT_COLLECTION,
        embedder_provider: str = "auto",
        max_chunk_chars: int = 900,
        overlap_chars: int = 120,
        in_memory: bool = False,
    ) -> None:
        import chromadb

        self.resumes_dir = Path(resumes_dir)
        self.chroma_dir = Path(chroma_dir)
        self.collection_name = collection_name
        self.max_chunk_chars = max_chunk_chars
        self.overlap_chars = overlap_chars
        self.in_memory = in_memory
        self.embedder = build_embedder(embedder_provider)

        if in_memory:
            self.client = chromadb.EphemeralClient()
        else:
            self.chroma_dir.mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(path=str(self.chroma_dir))

        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine", "embedder": self.embedder.name},
        )
        self.last_build_stats: dict[str, Any] = {}

    def load_resumes(self) -> list[dict[str, Any]]:
        """Load all supported resume documents using Milestone 1's ``fs_tools``."""
        files = list_files(str(self.resumes_dir))
        loaded: list[dict[str, Any]] = []
        for entry in files:
            if entry["extension"] not in SUPPORTED_EXTENSIONS:
                continue
            data = read_file(entry["filepath"])
            if data.get("success"):
                rel_path = entry["filepath"]
                try:
                    rel_path = str(Path(entry["filepath"]).resolve().relative_to(PROJECT_DIR.resolve()))
                except ValueError:
                    pass
                data["relative_path"] = rel_path.replace("\\", "/")
                loaded.append(data)
        return loaded

    def build_index(self, reset: bool = True) -> dict[str, Any]:
        """Load, chunk, extract metadata, embed, and persist resumes in ChromaDB."""
        t0 = time.perf_counter()
        if reset:
            try:
                self.client.delete_collection(self.collection_name)
            except Exception:
                pass
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine", "embedder": self.embedder.name},
            )

        resumes = self.load_resumes()
        all_chunks: list[ResumeChunk] = []
        for doc in resumes:
            meta = extract_metadata(doc["content"], doc["relative_path"])
            chunks = chunk_resume_by_section(
                doc["content"],
                doc["relative_path"],
                metadata=meta,
                max_chunk_chars=self.max_chunk_chars,
                overlap_chars=self.overlap_chars,
            )
            all_chunks.extend(chunks)

        texts = [c.text for c in all_chunks]
        t_embed = time.perf_counter()
        embeddings = self.embedder.embed_documents(texts) if texts else []
        embed_ms = (time.perf_counter() - t_embed) * 1000

        # Upsert in batches to stay comfortable for remote APIs and ChromaDB limits
        batch_size = 64
        for i in range(0, len(all_chunks), batch_size):
            batch = all_chunks[i : i + batch_size]
            self.collection.upsert(
                ids=[c.chunk_id for c in batch],
                documents=[c.text for c in batch],
                metadatas=[c.metadata for c in batch],
                embeddings=embeddings[i : i + batch_size],
            )

        total_ms = (time.perf_counter() - t0) * 1000
        self.last_build_stats = {
            "resumes_indexed": len(resumes),
            "chunks_indexed": len(all_chunks),
            "embedding_provider": self.embedder.name,
            "embedding_dim": len(embeddings[0]) if embeddings else 0,
            "embed_time_ms": round(embed_ms, 2),
            "total_build_time_ms": round(total_ms, 2),
            "collection_name": self.collection_name,
        }
        return self.last_build_stats

    def query_chunks(
        self,
        query_text: str,
        n_results: int = 25,
        min_experience_years: float | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve top-N semantically similar resume chunks with optional metadata filtering."""
        query_embedding = self.embedder.embed_query(query_text)
        where_filter: dict[str, Any] | None = None
        if min_experience_years is not None and min_experience_years > 0:
            where_filter = {"experience_years": {"$gte": float(min_experience_years)}}

        total_in_collection = self.collection.count()
        if total_in_collection == 0:
            return []
        capped_n = min(n_results, total_in_collection)

        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=capped_n,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        hits: list[dict[str, Any]] = []
        ids = results.get("ids", [[]])[0]
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]
        for chunk_id, doc, meta, dist in zip(ids, docs, metas, dists):
            # Chroma cosine distance is in [0, 2]; convert to similarity in [0, 1]
            similarity = max(0.0, min(1.0, 1.0 - float(dist)))
            hits.append(
                {
                    "chunk_id": chunk_id,
                    "text": doc,
                    "metadata": meta,
                    "distance": float(dist),
                    "similarity": similarity,
                }
            )
        return hits

    def list_candidates(self) -> list[dict[str, Any]]:
        """Return deduplicated metadata for all indexed candidates."""
        raw = self.collection.get(include=["metadatas"])
        seen: dict[str, dict[str, Any]] = {}
        for meta in raw.get("metadatas", []):
            key = str(meta.get("resume_path", ""))
            if key and key not in seen:
                seen[key] = dict(meta)
        return sorted(seen.values(), key=lambda m: str(m.get("candidate_name", "")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and inspect the Resume RAG vector index.")
    parser.add_argument("--resumes-dir", default=str(DEFAULT_RESUMES_DIR))
    parser.add_argument("--chroma-dir", default=str(DEFAULT_CHROMA_DIR))
    parser.add_argument("--collection", default=DEFAULT_COLLECTION)
    parser.add_argument(
        "--embedder",
        default="auto",
        choices=("auto", "chroma", "openai", "gemini", "huggingface", "tfidf"),
    )
    parser.add_argument("--build", action="store_true", help="Build/rebuild the ChromaDB index.")
    parser.add_argument("--stats", action="store_true", help="Print collection statistics.")
    args = parser.parse_args(argv)

    rag = ResumeRAGPipeline(
        resumes_dir=args.resumes_dir,
        chroma_dir=args.chroma_dir,
        collection_name=args.collection,
        embedder_provider=args.embedder,
    )

    if args.build or rag.collection.count() == 0:
        stats = rag.build_index(reset=True)
        print("Built ChromaDB index:")
        for key, value in stats.items():
            print(f"  {key}: {value}")
    if args.stats or not args.build:
        candidates = rag.list_candidates()
        print(f"\nCollection '{rag.collection_name}': {rag.collection.count()} chunks across {len(candidates)} resumes.")
        for c in candidates[:5]:
            print(f"  - {c['candidate_name']} ({c['experience_years']} yrs, {c['degree_level']}) | {c['resume_path']}")
        if len(candidates) > 5:
            print(f"  ... (+{len(candidates) - 5} more)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

