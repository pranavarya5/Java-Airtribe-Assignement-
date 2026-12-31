"""LLM-powered file system assistant with structured function calling / tool use.

Integrates the core tools from ``fs_tools.py`` with OpenAI (default), Anthropic
Claude (optional), or an offline ``mock`` demo mode so the full tool-calling
workflow can be exercised even without an API key.

Examples:
    # Interactive mode (auto-detects OPENAI_API_KEY or ANTHROPIC_API_KEY)
    python llm_file_assistant.py

    # Single query with OpenAI
    python llm_file_assistant.py --query "Find resumes mentioning Python experience"

    # Run all three assignment example queries offline (real tool calls, simulated LLM)
    python llm_file_assistant.py --provider mock --run-examples
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from fs_tools import (
    SUPPORTED_EXTENSIONS,
    TOOL_SCHEMAS,
    execute_tool,
    get_anthropic_tool_schemas,
)

PROJECT_DIR = Path(__file__).resolve().parent
load_dotenv(PROJECT_DIR / ".env")

DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_ANTHROPIC_MODEL = "claude-3-5-sonnet-latest"
MAX_TOOL_ITERATIONS = 25

EXAMPLE_QUERIES: list[str] = [
    "Read all resumes in the resumes folder",
    "Find resumes mentioning Python experience",
    "Create a summary file for resume_john_doe.pdf",
]

SYSTEM_PROMPT = """You are an accurate, helpful Resume File System Assistant.
You have access to four file system tools:
- list_files(directory, extension=None): list files in a directory with metadata
- read_file(filepath): read and extract text from .pdf, .txt, or .docx files
- search_in_file(filepath, keyword, context_chars=80): case-insensitive keyword search with context
- write_file(filepath, content): write text content to a file (creates parent directories)

Guidelines:
1. Always inspect the filesystem with tools before making claims about file contents.
2. Resume files are stored in the 'resumes' directory by default unless the user specifies another path. Never read or expose secret files such as '.env'.
3. When asked to read or search across a folder, call list_files first, then issue read_file or search_in_file calls (in parallel when possible) on each relevant file. For keyword searches, answer using the context snippets returned by search_in_file unless full details are requested.
4. Never fabricate skills, contact details, or experience not present in the extracted text.
5. When creating summary files, write clean, well-structured Markdown inside the 'output/' folder unless the user specifies another destination, and report the exact output path.
6. If a tool returns an error, explain the issue clearly to the user and suggest a next step.
"""


def _summarize_tool_result(tool_name: str, result: Any) -> str:
    """Create a concise, readable terminal preview of a tool result."""
    if isinstance(result, list):
        names = [item.get("name", "?") for item in result[:8]]
        suffix = f", ... (+{len(result) - 8} more)" if len(result) > 8 else ""
        return f"Returned {len(result)} file(s): {', '.join(names)}{suffix}"

    if not isinstance(result, dict):
        return str(result)[:160]

    if not result.get("success", True):
        return f"ERROR ({result.get('error_type', 'Error')}): {result.get('error', 'Unknown error')}"

    if tool_name == "read_file":
        return (
            f"Read {result.get('filename')} ({result.get('extension')}, "
            f"{result.get('word_count')} words, {result.get('size_readable')})"
        )
    if tool_name == "search_in_file":
        return (
            f"Searched {result.get('filename')} for '{result.get('keyword')}': "
            f"{result.get('match_count')} match(es)"
        )
    if tool_name == "write_file":
        return (
            f"Wrote {result.get('filepath')} ({result.get('bytes_written')} bytes, "
            f"created_dirs={result.get('created_directories')})"
        )
    return json.dumps(result)[:160]


def _print_tool_call(name: str, arguments: dict[str, Any], verbose: bool) -> None:
    if verbose:
        args_str = json.dumps(arguments, ensure_ascii=False)
        print(f"  [Tool Call]   {name}({args_str})")


def _print_tool_result(name: str, result: Any, verbose: bool) -> None:
    if verbose:
        print(f"  [Tool Result] {_summarize_tool_result(name, result)}")


class BaseFileAssistant:
    """Common interface and tool-trace tracking for file system assistants."""

    provider_name: str = "base"

    def __init__(self, verbose: bool = True, max_iterations: int = MAX_TOOL_ITERATIONS) -> None:
        self.verbose = verbose
        self.max_iterations = max_iterations
        self.last_tool_trace: list[dict[str, Any]] = []

    def reset_history(self) -> None:
        """Clear conversation state between sessions."""
        self.last_tool_trace = []

    def _run_and_record(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Execute a tool, record it in ``last_tool_trace``, and optionally log it."""
        _print_tool_call(tool_name, arguments, self.verbose)
        result = execute_tool(tool_name, arguments)
        _print_tool_result(tool_name, result, self.verbose)
        self.last_tool_trace.append(
            {"tool": tool_name, "arguments": arguments, "result": result}
        )
        return result

    def ask(self, user_query: str) -> str:
        """Process a user query with tool calling and return the final response."""
        raise NotImplementedError


class OpenAIFileAssistant(BaseFileAssistant):
    """Tool-calling assistant backed by OpenAI Chat Completions API.

    Also works with OpenAI-compatible providers (Groq, Ollama, OpenRouter, etc.)
    when ``OPENAI_BASE_URL`` is set.
    """

    provider_name = "openai"

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        provider_label: str = "openai",
        verbose: bool = True,
        max_iterations: int = MAX_TOOL_ITERATIONS,
    ) -> None:
        super().__init__(verbose=verbose, max_iterations=max_iterations)
        from openai import OpenAI

        self.provider_name = provider_label
        resolved_key = api_key or os.getenv("OPENAI_API_KEY")
        if not resolved_key:
            raise ValueError(
                "OPENAI_API_KEY is not set. Add it to .env or pass --provider mock for offline demo."
            )

        resolved_base_url = base_url or os.getenv("OPENAI_BASE_URL") or None
        self.model = model or os.getenv("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL
        self.client = OpenAI(api_key=resolved_key, base_url=resolved_base_url)
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]

    def reset_history(self) -> None:
        super().reset_history()
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    def ask(self, user_query: str) -> str:
        self.last_tool_trace = []
        self.messages.append({"role": "user", "content": user_query})

        for _ in range(self.max_iterations):
            response = self.client.chat.completions.create(
                model=self.model,
                messages=self.messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
            )
            assistant_message = response.choices[0].message

            if not assistant_message.tool_calls:
                final_text = (assistant_message.content or "").strip()
                self.messages.append({"role": "assistant", "content": final_text})
                return final_text

            # Preserve the full message payload (including provider fields such as
            # Gemini's thought_signature inside tool_calls[].extra_content).
            self.messages.append(assistant_message.model_dump(exclude_none=True))

            for tool_call in assistant_message.tool_calls:
                tool_name = tool_call.function.name
                try:
                    arguments = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError as exc:
                    result: Any = {
                        "success": False,
                        "error_type": "JSONDecodeError",
                        "error": f"Invalid JSON arguments for '{tool_name}': {exc}",
                    }
                    self.last_tool_trace.append(
                        {"tool": tool_name, "arguments": {}, "result": result}
                    )
                else:
                    result = self._run_and_record(tool_name, arguments)

                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": tool_name,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

        return (
            "Stopped after reaching the maximum number of tool-calling iterations "
            f"({self.max_iterations}). Please try narrowing your request."
        )


class AnthropicFileAssistant(BaseFileAssistant):
    """Optional tool-calling assistant backed by the Anthropic Messages API."""

    provider_name = "anthropic"

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        verbose: bool = True,
        max_iterations: int = MAX_TOOL_ITERATIONS,
    ) -> None:
        super().__init__(verbose=verbose, max_iterations=max_iterations)
        try:
            from anthropic import Anthropic
        except ImportError as exc:
            raise ImportError(
                "The 'anthropic' package is not installed. Run: pip install anthropic"
            ) from exc

        resolved_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not resolved_key:
            raise ValueError(
                "ANTHROPIC_API_KEY is not set. Add it to .env or pass --provider mock for offline demo."
            )

        self.model = model or os.getenv("ANTHROPIC_MODEL") or DEFAULT_ANTHROPIC_MODEL
        self.client = Anthropic(api_key=resolved_key)
        self.messages: list[dict[str, Any]] = []
        self.tools = get_anthropic_tool_schemas()

    def reset_history(self) -> None:
        super().reset_history()
        self.messages = []

    def ask(self, user_query: str) -> str:
        self.last_tool_trace = []
        self.messages.append({"role": "user", "content": user_query})

        for _ in range(self.max_iterations):
            response = self.client.messages.create(
                model=self.model,
                max_tokens=2048,
                system=SYSTEM_PROMPT,
                tools=self.tools,
                messages=self.messages,
            )

            self.messages.append({"role": "assistant", "content": response.content})
            tool_uses = [block for block in response.content if block.type == "tool_use"]

            if not tool_uses:
                text_parts = [block.text for block in response.content if block.type == "text"]
                return "\n".join(text_parts).strip()

            tool_results_payload: list[dict[str, Any]] = []
            for block in tool_uses:
                result = self._run_and_record(block.name, dict(block.input))
                tool_results_payload.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
            self.messages.append({"role": "user", "content": tool_results_payload})

        return (
            "Stopped after reaching the maximum number of tool-calling iterations "
            f"({self.max_iterations})."
        )


class MockLLMFileAssistant(BaseFileAssistant):
    """Offline demo assistant that plans tool calls deterministically.

    Executes the real functions in ``fs_tools.py`` using the exact same tool
    dispatcher and trace logging as the live LLM backends, making it useful for
    local testing and offline demonstrations when no API key is configured.
    """

    provider_name = "mock"

    def __init__(self, resumes_dir: str = "resumes", verbose: bool = True) -> None:
        super().__init__(verbose=verbose)
        self.resumes_dir = resumes_dir

    @staticmethod
    def _extract_keyword(query: str) -> str:
        patterns = [
            r"mentioning\s+['\"]?([a-zA-Z0-9+#._-]+)['\"]?",
            r"search(?:ing)?\s+(?:for\s+)?['\"]?([a-zA-Z0-9+#._-]+)['\"]?",
            r"with\s+['\"]?([a-zA-Z0-9+#._-]+)['\"]?\s+(?:experience|skills?)",
            r"find\s+(?:resumes?\s+)?(?:for\s+)?['\"]?([a-zA-Z0-9+#._-]+)['\"]?",
        ]
        for pattern in patterns:
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                return match.group(1)
        return "Python"

    @staticmethod
    def _extract_summary_markdown(file_data: dict[str, Any]) -> str:
        content = file_data.get("content", "")
        raw_lines = [line.strip() for line in content.splitlines() if line.strip()]
        # Rejoin wrapped PDF bullet lines that don't start a new heading or bullet
        lines: list[str] = []
        section_headers = {"PROFESSIONAL SUMMARY", "SKILLS", "TECHNICAL SKILLS", "EXPERIENCE", "WORK EXPERIENCE", "EDUCATION"}
        for ln in raw_lines:
            if (
                lines
                and lines[-1].startswith(("-", "*"))
                and not ln.startswith(("-", "*"))
                and ln.upper() not in section_headers
                and "|" not in ln
                and ":" not in ln[:20]
            ):
                lines[-1] = f"{lines[-1]} {ln}"
            else:
                lines.append(ln)

        candidate_name = lines[0] if lines else file_data.get("filename", "Candidate")
        candidate_role = lines[1] if len(lines) > 1 else "Not specified"
        contact_line = next(
            (line for line in lines if "@" in line or "email:" in line.lower()),
            "Not provided",
        )
        skill_lines = [
            line
            for line in lines
            if (line.startswith(("-", "*")) or "|" in line)
            and line != contact_line
            and "category" not in line.lower()
        ]
        highlights = skill_lines[:8]

        bullet_block = "\n".join(
            f"- {item.lstrip('-* ').strip()}" for item in highlights
        ) or "- Review full resume text for detailed highlights."

        return (
            f"# Resume Summary: {candidate_name}\n\n"
            f"- **Source File:** `{file_data.get('filename')}`\n"
            f"- **Format:** `{file_data.get('extension')}` ({file_data.get('size_readable')})\n"
            f"- **Word Count:** {file_data.get('word_count')}\n"
            f"- **Role / Headline:** {candidate_role}\n"
            f"- **Contact:** {contact_line}\n\n"
            f"## Key Skills & Highlights\n"
            f"{bullet_block}\n\n"
            f"---\n"
            f"*Generated by llm_file_assistant.py (mock offline mode) from extracted text.*\n"
        )

    def ask(self, user_query: str) -> str:
        self.last_tool_trace = []
        lower = user_query.lower()

        # Intent 1: Create a summary file for a specific resume
        file_match = re.search(r"([a-zA-Z0-9_.-]+\.(?:pdf|txt|docx))", user_query, re.IGNORECASE)
        if file_match and any(word in lower for word in ("summary", "summarize", "write", "create")):
            filename = file_match.group(1)
            source_path = (
                filename if Path(filename).exists() else str(Path(self.resumes_dir) / filename)
            )
            file_data = self._run_and_record("read_file", {"filepath": source_path})
            if not isinstance(file_data, dict) or not file_data.get("success"):
                return f"Could not create summary because reading '{source_path}' failed: {file_data}"

            summary_md = self._extract_summary_markdown(file_data)
            output_path = str(Path("output") / f"summary_{Path(filename).stem}.md")
            write_result = self._run_and_record(
                "write_file",
                {"filepath": output_path, "content": summary_md},
            )
            if isinstance(write_result, dict) and write_result.get("success"):
                return (
                    f"[MOCK MODE] Created summary for '{filename}' at "
                    f"`{write_result['filepath']}` ({write_result['bytes_written']} bytes)."
                )
            return f"Failed to write summary file: {write_result}"

        # Intent 2: Read a single named file
        if file_match and "read" in lower:
            filename = file_match.group(1)
            source_path = (
                filename if Path(filename).exists() else str(Path(self.resumes_dir) / filename)
            )
            file_data = self._run_and_record("read_file", {"filepath": source_path})
            if not isinstance(file_data, dict) or not file_data.get("success"):
                return f"Failed to read '{source_path}': {file_data}"
            preview = file_data["content"][:400].replace("\n", "\n  ")
            return (
                f"[MOCK MODE] {file_data['filename']} ({file_data['word_count']} words):\n"
                f"  {preview}..."
            )

        # Intent 3: Find / search resumes by keyword
        if any(word in lower for word in ("find", "search", "mention", "keyword", "filter")):
            keyword = self._extract_keyword(user_query)
            files = self._run_and_record("list_files", {"directory": self.resumes_dir})
            if not isinstance(files, list):
                return f"Could not list directory '{self.resumes_dir}': {files}"

            hits: list[str] = []
            for entry in files:
                if entry.get("extension") not in SUPPORTED_EXTENSIONS:
                    continue
                res = self._run_and_record(
                    "search_in_file",
                    {"filepath": entry["filepath"], "keyword": keyword},
                )
                if isinstance(res, dict) and res.get("success") and res.get("found"):
                    snippet = res["matches"][0]["context"]
                    hits.append(
                        f"- **{res['filename']}** ({res['match_count']} match(es)): {snippet}"
                    )

            if not hits:
                return f"[MOCK MODE] No resumes in '{self.resumes_dir}' mentioned '{keyword}'."
            return (
                f"[MOCK MODE] Found {len(hits)} resume(s) mentioning '{keyword}':\n"
                + "\n".join(hits)
            )

        # Intent 4: List/read all resumes in the folder (default overview)
        ext_match = re.search(r"\b(pdf|docx|txt)\b", lower)
        list_args: dict[str, Any] = {"directory": self.resumes_dir}
        if ext_match and "all" not in lower:
            list_args["extension"] = f".{ext_match.group(1)}"

        files = self._run_and_record("list_files", list_args)
        if not isinstance(files, list):
            return f"Could not list directory '{self.resumes_dir}': {files}"

        if "read" not in lower and "all" not in lower:
            lines = [
                f"- **{f['name']}** ({f['size_readable']}, modified {f['modified_date']})"
                for f in files
            ]
            return f"[MOCK MODE] Files in '{self.resumes_dir}' ({len(files)}):\n" + "\n".join(lines)

        summaries: list[str] = []
        for entry in files:
            if entry.get("extension") not in SUPPORTED_EXTENSIONS:
                continue
            data = self._run_and_record("read_file", {"filepath": entry["filepath"]})
            if isinstance(data, dict) and data.get("success"):
                content_lines = [ln.strip() for ln in data["content"].splitlines() if ln.strip()]
                name = content_lines[0] if content_lines else data["filename"]
                role = content_lines[1] if len(content_lines) > 1 else "Role not listed"
                summaries.append(
                    f"- **{data['filename']}** — {name}, {role} ({data['word_count']} words)"
                )
            else:
                summaries.append(f"- **{entry['name']}** — Error: {data.get('error')}")

        return (
            f"[MOCK MODE] Read {len(summaries)} resume(s) from '{self.resumes_dir}':\n"
            + "\n".join(summaries)
        )


def build_assistant(
    provider: str = "auto",
    model: str | None = None,
    resumes_dir: str = "resumes",
    verbose: bool = True,
) -> BaseFileAssistant:
    """Instantiate the requested assistant backend."""
    selected = provider.lower().strip()
    if selected == "auto":
        env_provider = os.getenv("LLM_PROVIDER", "").lower().strip()
        if env_provider in {"openai", "gemini", "anthropic", "mock"}:
            selected = env_provider
        elif os.getenv("OPENAI_API_KEY"):
            selected = "openai"
        elif os.getenv("GEMINI_API_KEY"):
            selected = "gemini"
        elif os.getenv("ANTHROPIC_API_KEY"):
            selected = "anthropic"
        else:
            raise ValueError(
                "No LLM API key detected.\n"
                "Set OPENAI_API_KEY, GEMINI_API_KEY, or ANTHROPIC_API_KEY in a .env file "
                "(see .env.example),\n"
                "or run offline demo mode with: python llm_file_assistant.py --provider mock"
            )

    if selected == "openai":
        return OpenAIFileAssistant(model=model, verbose=verbose)
    if selected == "gemini":
        gemini_key = os.getenv("GEMINI_API_KEY")
        if not gemini_key:
            raise ValueError(
                "GEMINI_API_KEY is not set. Add it to .env or pass --provider mock for offline demo."
            )
        gemini_model = model or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
        return OpenAIFileAssistant(
            model=gemini_model,
            api_key=gemini_key,
            base_url=os.getenv("GEMINI_BASE_URL") or GEMINI_OPENAI_BASE_URL,
            provider_label="gemini",
            verbose=verbose,
        )
    if selected == "anthropic":
        return AnthropicFileAssistant(model=model, verbose=verbose)
    if selected == "mock":
        return MockLLMFileAssistant(resumes_dir=resumes_dir, verbose=verbose)

    raise ValueError(
        f"Unsupported provider '{provider}'. Choose from: auto, openai, gemini, anthropic, mock."
    )


def _run_interactive_loop(assistant: BaseFileAssistant) -> None:
    print(f"\nLLM File Assistant ready (provider: {assistant.provider_name}).")
    print("Type your question, 'examples' to see sample prompts, 'clear' to reset, or 'exit' to quit.\n")

    while True:
        try:
            user_input = input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "q"}:
            print("Goodbye!")
            break
        if user_input.lower() == "clear":
            assistant.reset_history()
            print("Conversation history cleared.\n")
            continue
        if user_input.lower() in {"help", "examples"}:
            print("Sample queries:")
            for idx, q in enumerate(EXAMPLE_QUERIES, start=1):
                print(f"  {idx}. {q}")
            print()
            continue

        answer = assistant.ask(user_input)
        print(f"\nAssistant >\n{answer}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="LLM-powered File System Assistant for reading, searching, and summarizing resumes."
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "openai", "gemini", "anthropic", "mock"),
        default="auto",
        help="LLM backend to use (default: auto-detect from environment).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override the default model name for the selected provider.",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="Execute a single query and exit.",
    )
    parser.add_argument(
        "--run-examples",
        action="store_true",
        help="Run the three example queries from the assignment prompt.",
    )
    parser.add_argument(
        "--resumes-dir",
        default="resumes",
        help="Directory containing resume files (used by mock mode, default: resumes).",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress verbose tool-call trace logging.",
    )
    args = parser.parse_args(argv)

    try:
        assistant = build_assistant(
            provider=args.provider,
            model=args.model,
            resumes_dir=args.resumes_dir,
            verbose=not args.quiet,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.run_examples:
        print(f"Running {len(EXAMPLE_QUERIES)} example queries (provider: {assistant.provider_name})\n")
        for idx, query in enumerate(EXAMPLE_QUERIES, start=1):
            print(f"=== Example {idx}: {query} ===")
            answer = assistant.ask(query)
            print(f"\nAssistant >\n{answer}\n")
        return 0

    if args.query:
        answer = assistant.ask(args.query)
        print(f"\nAssistant >\n{answer}")
        return 0

    _run_interactive_loop(assistant)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
