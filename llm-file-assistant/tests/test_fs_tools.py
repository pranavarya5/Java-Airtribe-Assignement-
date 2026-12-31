"""Unit and integration tests for fs_tools.py and llm_file_assistant.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import fs_tools  # noqa: E402
from llm_file_assistant import MockLLMFileAssistant  # noqa: E402

RESUMES_DIR = PROJECT_ROOT / "resumes"


class TestReadFile:
    def test_read_pdf_resume(self) -> None:
        result = fs_tools.read_file(str(RESUMES_DIR / "resume_john_doe.pdf"))
        assert result["success"] is True
        assert result["extension"] == ".pdf"
        assert result["page_count"] >= 1
        assert result["word_count"] > 50
        assert "John Doe" in result["content"]
        assert "Python" in result["content"]

    def test_read_docx_resume_includes_table_content(self) -> None:
        result = fs_tools.read_file(str(RESUMES_DIR / "resume_priya_nair.docx"))
        assert result["success"] is True
        assert result["extension"] == ".docx"
        assert result["table_count"] >= 1
        assert "Priya Nair" in result["content"]
        assert "Django" in result["content"]
        assert "Kubernetes" in result["content"]

    def test_read_txt_resume(self) -> None:
        result = fs_tools.read_file(str(RESUMES_DIR / "resume_david_kim.txt"))
        assert result["success"] is True
        assert result["extension"] == ".txt"
        assert result["line_count"] > 10
        assert "Spring Boot" in result["content"]

    def test_read_missing_file_returns_structured_error(self) -> None:
        result = fs_tools.read_file(str(RESUMES_DIR / "does_not_exist.pdf"))
        assert result["success"] is False
        assert result["error_type"] == "FileNotFoundError"

    def test_read_unsupported_extension(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "data.csv"
        csv_file.write_text("a,b\n1,2\n", encoding="utf-8")
        result = fs_tools.read_file(str(csv_file))
        assert result["success"] is False
        assert result["error_type"] == "UnsupportedFileTypeError"

    def test_read_directory_path_returns_error(self) -> None:
        result = fs_tools.read_file(str(RESUMES_DIR))
        assert result["success"] is False
        assert result["error_type"] == "IsADirectoryError"


class TestListFiles:
    def test_list_all_resumes_and_metadata(self) -> None:
        files = fs_tools.list_files(str(RESUMES_DIR))
        assert len(files) == 8
        required_keys = {"name", "filepath", "extension", "size_bytes", "size_readable", "modified_date"}
        for entry in files:
            assert required_keys.issubset(entry.keys())
            assert entry["size_bytes"] > 0

    def test_list_files_filters_extension_case_insensitive(self) -> None:
        pdfs = fs_tools.list_files(str(RESUMES_DIR), extension="PDF")
        docx = fs_tools.list_files(str(RESUMES_DIR), extension=".docx")
        txts = fs_tools.list_files(str(RESUMES_DIR), extension=".txt")
        assert len(pdfs) == 3
        assert len(docx) == 3
        assert len(txts) == 2

    def test_list_files_missing_directory_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            fs_tools.list_files(str(tmp_path / "missing_folder"))


class TestWriteFile:
    def test_write_file_creates_nested_directories(self, tmp_path: Path) -> None:
        target = tmp_path / "nested" / "reports" / "summary.md"
        result = fs_tools.write_file(str(target), "# Summary\nHello world\n")
        assert result["success"] is True
        assert result["created_directories"] is True
        assert result["bytes_written"] > 0
        assert target.read_text(encoding="utf-8") == "# Summary\nHello world\n"

    def test_write_file_to_directory_returns_error(self, tmp_path: Path) -> None:
        result = fs_tools.write_file(str(tmp_path), "content")
        assert result["success"] is False
        assert result["error_type"] == "IsADirectoryError"


class TestSearchInFile:
    def test_search_case_insensitive_in_pdf(self) -> None:
        result = fs_tools.search_in_file(str(RESUMES_DIR / "resume_john_doe.pdf"), "pYtHoN")
        assert result["success"] is True
        assert result["found"] is True
        assert result["match_count"] >= 2
        first = result["matches"][0]
        assert first["match_text"].lower() == "python"
        assert "context" in first and "python" in first["context"].lower()
        assert first["line_number"] >= 1

    def test_search_in_docx_table(self) -> None:
        result = fs_tools.search_in_file(str(RESUMES_DIR / "resume_priya_nair.docx"), "kubernetes")
        assert result["success"] is True
        assert result["found"] is True

    def test_search_no_match(self) -> None:
        result = fs_tools.search_in_file(str(RESUMES_DIR / "resume_david_kim.txt"), "rustlang")
        assert result["success"] is True
        assert result["found"] is False
        assert result["match_count"] == 0

    def test_search_empty_keyword_returns_error(self) -> None:
        result = fs_tools.search_in_file(str(RESUMES_DIR / "resume_david_kim.txt"), "   ")
        assert result["success"] is False
        assert result["error_type"] == "ValueError"


class TestToolRegistryAndSchemas:
    def test_all_four_tools_exposed_in_schemas(self) -> None:
        schema_names = {s["function"]["name"] for s in fs_tools.TOOL_SCHEMAS}
        assert schema_names == {"read_file", "list_files", "write_file", "search_in_file"}
        anthropic_names = {s["name"] for s in fs_tools.get_anthropic_tool_schemas()}
        assert anthropic_names == schema_names

    def test_execute_unknown_tool_is_safe(self) -> None:
        result = fs_tools.execute_tool("delete_everything", {})
        assert result["success"] is False
        assert result["error_type"] == "UnknownToolError"


class TestMockLLMFileAssistant:
    def test_mock_search_python_uses_list_and_search_tools(self) -> None:
        assistant = MockLLMFileAssistant(resumes_dir=str(RESUMES_DIR), verbose=False)
        reply = assistant.ask("Find resumes mentioning Python experience")
        tools_called = [step["tool"] for step in assistant.last_tool_trace]
        assert tools_called[0] == "list_files"
        assert "search_in_file" in tools_called
        assert "resume_john_doe.pdf" in reply
        assert "resume_jane_smith.pdf" in reply
        assert "resume_priya_nair.docx" in reply
        assert "resume_emily_brooks.txt" in reply

    def test_mock_create_summary_writes_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        assistant = MockLLMFileAssistant(resumes_dir=str(RESUMES_DIR), verbose=False)
        reply = assistant.ask("Create a summary file for resume_john_doe.pdf")
        tools_called = [step["tool"] for step in assistant.last_tool_trace]
        assert tools_called == ["read_file", "write_file"]
        summary_file = tmp_path / "output" / "summary_resume_john_doe.md"
        assert summary_file.exists()
        assert "John Doe" in summary_file.read_text(encoding="utf-8")
        assert "summary_resume_john_doe.md" in reply

