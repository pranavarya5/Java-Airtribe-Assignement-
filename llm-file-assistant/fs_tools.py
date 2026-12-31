"""Core file system tools for reading, listing, writing, and searching resume documents.

Provides four structured, documented Python tools intended for direct use and
for LLM function-calling / tool-use integration:

- ``read_file(filepath: str) -> dict``
- ``list_files(directory: str, extension: str = None) -> list``
- ``write_file(filepath: str, content: str) -> dict``
- ``search_in_file(filepath: str, keyword: str) -> dict``

Also exposes OpenAI-compatible JSON schemas (``TOOL_SCHEMAS``), a name-to-callable
registry (``TOOL_REGISTRY``), and a safe dispatcher (``execute_tool``).
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SUPPORTED_EXTENSIONS: tuple[str, ...] = (".pdf", ".txt", ".docx")
DEFAULT_CONTEXT_CHARS: int = 80


def _format_iso_timestamp(timestamp: float) -> str:
    """Convert a POSIX timestamp into an ISO-8601 UTC string."""
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(timespec="seconds")


def _format_file_size(size_bytes: int) -> str:
    """Return a human-readable representation of a file size in bytes."""
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(size_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024
    return f"{size_bytes} B"


def _normalize_extension(extension: str | None) -> str | None:
    """Normalize a file extension filter to lowercase with a leading dot."""
    if extension is None:
        return None
    cleaned = extension.strip().lower()
    if not cleaned:
        return None
    if not cleaned.startswith("."):
        cleaned = f".{cleaned}"
    return cleaned


def _error_response(filepath: str, error_type: str, message: str, **extra: Any) -> dict[str, Any]:
    """Build a consistent error response dictionary."""
    response: dict[str, Any] = {
        "success": False,
        "filepath": filepath,
        "error_type": error_type,
        "error": message,
    }
    response.update(extra)
    return response


def _read_txt(path: Path) -> tuple[str, dict[str, Any]]:
    """Read plain text files with encoding fallback."""
    encodings = ("utf-8", "utf-8-sig", "cp1252", "latin-1")
    last_error: UnicodeDecodeError | None = None
    for encoding in encodings:
        try:
            content = path.read_text(encoding=encoding)
            line_count = len(content.splitlines()) if content else 0
            return content, {"encoding": encoding, "line_count": line_count}
        except UnicodeDecodeError as exc:
            last_error = exc
    raise ValueError(f"Unable to decode text file '{path}': {last_error}")


def _read_pdf(path: Path) -> tuple[str, dict[str, Any]]:
    """Extract text content from all pages of a PDF file using pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "The 'pypdf' package is required to read PDF files. Install it with: pip install pypdf"
        ) from exc

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # pragma: no cover - depends on encrypted PDF
            raise PermissionError(f"PDF file '{path}' is encrypted and cannot be read.") from exc

    page_texts: list[str] = []
    for index, page in enumerate(reader.pages, start=1):
        extracted = (page.extract_text() or "").strip()
        if extracted:
            page_texts.append(extracted)
        else:
            page_texts.append(f"[Page {index}: no extractable text]")

    content = "\n\n".join(page_texts).strip()
    return content, {"page_count": len(reader.pages)}


def _read_docx(path: Path) -> tuple[str, dict[str, Any]]:
    """Extract text content from paragraphs and tables in a DOCX file."""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError(
            "The 'python-docx' package is required to read DOCX files. "
            "Install it with: pip install python-docx"
        ) from exc

    document = Document(str(path))
    sections: list[str] = []

    paragraph_count = 0
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            sections.append(text)
            paragraph_count += 1

    table_count = len(document.tables)
    for table in document.tables:
        for row in table.rows:
            row_values = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            non_empty = [val for val in row_values if val]
            if non_empty:
                sections.append(" | ".join(non_empty))

    content = "\n".join(sections).strip()
    return content, {"paragraph_count": paragraph_count, "table_count": table_count}


def read_file(filepath: str) -> dict[str, Any]:
    """Read a resume file (PDF, TXT, or DOCX) and return extracted text with metadata.

    Handles common I/O, format, encoding, and parser errors gracefully by returning
    a structured dictionary with ``success=False`` rather than raising exceptions.

    Args:
        filepath: Path to the file to read. Supported extensions: ``.pdf``, ``.txt``, ``.docx``.

    Returns:
        A dictionary containing:
        - On success: ``success`` (True), ``filepath``, ``filename``, ``extension``,
          ``size_bytes``, ``size_readable``, ``modified_date``, ``content``,
          ``char_count``, ``word_count``, and format-specific metadata (e.g.,
          ``page_count`` for PDF, ``paragraph_count``/``table_count`` for DOCX,
          ``encoding``/``line_count`` for TXT).
        - On failure: ``success`` (False), ``filepath``, ``error_type``, and ``error``.
    """
    if not isinstance(filepath, str) or not filepath.strip():
        return _error_response(str(filepath), "ValueError", "filepath must be a non-empty string.")

    path = Path(filepath)
    if not path.exists():
        return _error_response(filepath, "FileNotFoundError", f"File not found: {filepath}")
    if not path.is_file():
        return _error_response(filepath, "IsADirectoryError", f"Path is not a file: {filepath}")

    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(SUPPORTED_EXTENSIONS)
        return _error_response(
            filepath,
            "UnsupportedFileTypeError",
            f"Unsupported file type '{extension or '(none)'}'. Supported types: {allowed}",
        )

    try:
        stat = path.stat()
        if extension == ".txt":
            content, format_meta = _read_txt(path)
        elif extension == ".pdf":
            content, format_meta = _read_pdf(path)
        else:
            content, format_meta = _read_docx(path)

        word_count = len(content.split())
        response: dict[str, Any] = {
            "success": True,
            "filepath": str(path),
            "filename": path.name,
            "extension": extension,
            "size_bytes": stat.st_size,
            "size_readable": _format_file_size(stat.st_size),
            "modified_date": _format_iso_timestamp(stat.st_mtime),
            "content": content,
            "char_count": len(content),
            "word_count": word_count,
        }
        response.update(format_meta)
        return response

    except PermissionError as exc:
        return _error_response(filepath, "PermissionError", str(exc))
    except Exception as exc:
        return _error_response(filepath, type(exc).__name__, f"Failed to read '{filepath}': {exc}")


def list_files(directory: str, extension: str | None = None) -> list[dict[str, Any]]:
    """List files in a directory with optional extension filtering and metadata.

    Only direct child files are included (subdirectories are skipped). Results are
    sorted alphabetically by filename (case-insensitive).

    Args:
        directory: Path to the directory to inspect.
        extension: Optional file extension filter (e.g., ``".pdf"``, ``"txt"``).
            Matching is case-insensitive.

    Returns:
        A list of dictionaries, each containing ``name``, ``filepath``, ``extension``,
        ``size_bytes``, ``size_readable``, and ``modified_date`` (ISO-8601 UTC).

    Raises:
        ValueError: If ``directory`` is empty or not a string.
        FileNotFoundError: If ``directory`` does not exist.
        NotADirectoryError: If ``directory`` is not a directory.
        PermissionError: If the directory cannot be accessed.
    """
    if not isinstance(directory, str) or not directory.strip():
        raise ValueError("directory must be a non-empty string.")

    dir_path = Path(directory)
    if not dir_path.exists():
        raise FileNotFoundError(f"Directory not found: {directory}")
    if not dir_path.is_dir():
        raise NotADirectoryError(f"Path is not a directory: {directory}")

    normalized_ext = _normalize_extension(extension)
    results: list[dict[str, Any]] = []

    for entry in dir_path.iterdir():
        if not entry.is_file():
            continue
        entry_ext = entry.suffix.lower()
        if normalized_ext is not None and entry_ext != normalized_ext:
            continue
        stat = entry.stat()
        results.append(
            {
                "name": entry.name,
                "filepath": str(entry),
                "extension": entry_ext,
                "size_bytes": stat.st_size,
                "size_readable": _format_file_size(stat.st_size),
                "modified_date": _format_iso_timestamp(stat.st_mtime),
            }
        )

    results.sort(key=lambda item: item["name"].lower())
    return results


def write_file(filepath: str, content: str) -> dict[str, Any]:
    """Write text content to a file, creating parent directories if needed.

    Args:
        filepath: Destination file path.
        content: Text content to write (UTF-8 encoded).

    Returns:
        A dictionary containing ``success`` (bool) and metadata (``filepath``,
        ``filename``, ``bytes_written``, ``char_count``, ``created_directories``,
        ``modified_date``) on success, or ``error_type`` and ``error`` on failure.
    """
    if not isinstance(filepath, str) or not filepath.strip():
        return _error_response(str(filepath), "ValueError", "filepath must be a non-empty string.")
    if not isinstance(content, str):
        return _error_response(filepath, "TypeError", "content must be a string.")

    path = Path(filepath)
    if path.exists() and path.is_dir():
        return _error_response(filepath, "IsADirectoryError", f"Destination is a directory: {filepath}")

    try:
        parent = path.parent
        created_directories = False
        if parent and str(parent) not in ("", ".") and not parent.exists():
            os.makedirs(parent, exist_ok=True)
            created_directories = True

        encoded = content.encode("utf-8")
        path.write_bytes(encoded)
        stat = path.stat()

        return {
            "success": True,
            "filepath": str(path),
            "filename": path.name,
            "bytes_written": len(encoded),
            "char_count": len(content),
            "created_directories": created_directories,
            "modified_date": _format_iso_timestamp(stat.st_mtime),
        }
    except PermissionError as exc:
        return _error_response(filepath, "PermissionError", str(exc))
    except OSError as exc:
        return _error_response(filepath, type(exc).__name__, f"Failed to write '{filepath}': {exc}")


def search_in_file(
    filepath: str,
    keyword: str,
    context_chars: int = DEFAULT_CONTEXT_CHARS,
) -> dict[str, Any]:
    """Search for a keyword inside a PDF, TXT, or DOCX file (case-insensitive).

    Returns every match along with surrounding text context and line number.

    Args:
        filepath: Path to the file to search.
        keyword: Substring/keyword to look for (case-insensitive).
        context_chars: Number of characters of surrounding text before and after
            each match (defaults to 80).

    Returns:
        A dictionary containing ``success``, ``filepath``, ``filename``, ``keyword``,
        ``found`` (bool), ``match_count`` (int), and ``matches`` (list of match dicts
        with ``match_text``, ``start_index``, ``end_index``, ``line_number``, and
        ``context``). On error, returns ``success=False``, ``error_type``, and ``error``.
    """
    if not isinstance(keyword, str) or not keyword.strip():
        return _error_response(
            str(filepath),
            "ValueError",
            "keyword must be a non-empty string.",
            keyword=keyword,
        )

    if context_chars < 0:
        context_chars = 0

    file_data = read_file(filepath)
    if not file_data.get("success"):
        return _error_response(
            filepath,
            file_data.get("error_type", "ReadError"),
            file_data.get("error", f"Could not read '{filepath}'."),
            keyword=keyword,
        )

    content: str = file_data["content"]
    pattern = re.compile(re.escape(keyword), re.IGNORECASE)
    matches: list[dict[str, Any]] = []

    for match in pattern.finditer(content):
        start, end = match.span()
        ctx_start = max(0, start - context_chars)
        ctx_end = min(len(content), end + context_chars)

        prefix = "..." if ctx_start > 0 else ""
        suffix = "..." if ctx_end < len(content) else ""
        snippet = content[ctx_start:ctx_end].replace("\r\n", " ").replace("\n", " ").strip()
        line_number = content.count("\n", 0, start) + 1

        matches.append(
            {
                "match_text": match.group(0),
                "start_index": start,
                "end_index": end,
                "line_number": line_number,
                "context": f"{prefix}{snippet}{suffix}",
            }
        )

    return {
        "success": True,
        "filepath": file_data["filepath"],
        "filename": file_data["filename"],
        "keyword": keyword,
        "found": bool(matches),
        "match_count": len(matches),
        "matches": matches,
    }


TOOL_REGISTRY: dict[str, Callable[..., Any]] = {
    "read_file": read_file,
    "list_files": list_files,
    "write_file": write_file,
    "search_in_file": search_in_file,
}


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": (
                "Read a resume or document file (.pdf, .txt, or .docx), extract its full "
                "text content, and return structured metadata."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Path to the file to read (e.g., 'resumes/resume_john_doe.pdf').",
                    }
                },
                "required": ["filepath"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": (
                "List all files in a directory with metadata (name, filepath, extension, "
                "size, modified date). Optionally filter by file extension."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "directory": {
                        "type": "string",
                        "description": "Path to the directory to list (e.g., 'resumes').",
                    },
                    "extension": {
                        "type": "string",
                        "description": "Optional extension filter such as '.pdf', '.txt', or '.docx'.",
                    },
                },
                "required": ["directory"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Write text content to a file, automatically creating parent directories if "
                "they do not exist."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Destination file path (e.g., 'output/resume_john_doe_summary.md').",
                    },
                    "content": {
                        "type": "string",
                        "description": "UTF-8 text content to write to the file.",
                    },
                },
                "required": ["filepath", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_in_file",
            "description": (
                "Perform a case-insensitive keyword search inside a .pdf, .txt, or .docx file "
                "and return all matches with surrounding text context and line numbers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Path to the file to search.",
                    },
                    "keyword": {
                        "type": "string",
                        "description": "Keyword or phrase to search for (case-insensitive).",
                    },
                    "context_chars": {
                        "type": "integer",
                        "description": "Characters of surrounding context to include around each match (default: 80).",
                        "minimum": 0,
                    },
                },
                "required": ["filepath", "keyword"],
                "additionalProperties": False,
            },
        },
    },
]


def get_anthropic_tool_schemas() -> list[dict[str, Any]]:
    """Convert ``TOOL_SCHEMAS`` into Anthropic Messages API tool format."""
    converted: list[dict[str, Any]] = []
    for schema in TOOL_SCHEMAS:
        fn = schema["function"]
        converted.append(
            {
                "name": fn["name"],
                "description": fn["description"],
                "input_schema": fn["parameters"],
            }
        )
    return converted


def execute_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    """Safely invoke a registered tool by name and catch unexpected errors.

    Used by LLM tool-calling loops so malformed arguments or I/O errors are
    returned as structured JSON payloads back to the model.
    """
    tool = TOOL_REGISTRY.get(tool_name)
    if tool is None:
        return {
            "success": False,
            "error_type": "UnknownToolError",
            "error": f"Unknown tool '{tool_name}'. Available tools: {', '.join(TOOL_REGISTRY)}",
        }

    try:
        return tool(**arguments)
    except Exception as exc:
        return {
            "success": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }

