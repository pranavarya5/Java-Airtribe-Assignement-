# LLM File System Assistant

A Python project demonstrating **LLM function calling / tool use**, structured tool schemas, programmatic file I/O, and multi-format resume parsing (**PDF, DOCX, TXT**).

## Project Structure

```text
llm-file-assistant/
├── fs_tools.py                        # Part A: Core file system tools + JSON schemas
├── llm_file_assistant.py              # Part B: OpenAI / Anthropic / Mock tool-calling CLI
├── requirements.txt                   # Python dependencies
├── .env.example                       # Environment variable template
├── .gitignore
├── scripts/
│   └── generate_sample_resumes.py     # Reproducible generator for the 8 sample resumes
├── resumes/                           # 8 realistic dummy resumes (PDF, DOCX, TXT)
│   ├── resume_john_doe.pdf
│   ├── resume_jane_smith.pdf
│   ├── resume_arjun_patel.pdf
│   ├── resume_priya_nair.docx
│   ├── resume_michael_chen.docx
│   ├── resume_sofia_garcia.docx
│   ├── resume_david_kim.txt
│   └── resume_emily_brooks.txt
├── output/                            # Generated summary files (created automatically)
└── tests/
    └── test_fs_tools.py               # Automated pytest suite
```

## Part A: Core File System Tools (`fs_tools.py`)

| Tool | Signature | Description |
| --- | --- | --- |
| `read_file` | `read_file(filepath: str) -> dict` | Extracts text from `.pdf` (`pypdf`), `.docx` (paragraphs **and** tables via `python-docx`), and `.txt` (with encoding fallbacks). Returns content + rich metadata and structured error dicts on failure. |
| `list_files` | `list_files(directory: str, extension: str = None) -> list` | Lists direct child files sorted alphabetically, with optional case-insensitive extension filter (`.pdf`, `txt`, etc.) and metadata (`name`, `filepath`, `extension`, `size_bytes`, `size_readable`, `modified_date`). |
| `write_file` | `write_file(filepath: str, content: str) -> dict` | Writes UTF-8 content, creates missing parent directories automatically, and returns a structured success/failure dict with bytes written. |
| `search_in_file` | `search_in_file(filepath: str, keyword: str, context_chars: int = 80) -> dict` | Performs case-insensitive keyword search across PDF, DOCX, and TXT files and returns match count, line numbers, and surrounding text context. |

`fs_tools.py` also exposes:
- `TOOL_SCHEMAS` — OpenAI Chat Completions JSON Schema definitions
- `get_anthropic_tool_schemas()` — Anthropic Messages API tool format
- `TOOL_REGISTRY` and `execute_tool(name, args)` — safe tool dispatch layer

## Part B: LLM Integration (`llm_file_assistant.py`)

Supports four backends:
1. **OpenAI (default if `OPENAI_API_KEY` is set)** — uses `openai` Chat Completions tool calling (`gpt-4o-mini` by default). Also works with OpenAI-compatible endpoints (Groq, Ollama, OpenRouter, etc.) via `OPENAI_BASE_URL`.
2. **Google Gemini (auto-selected if `GEMINI_API_KEY` is set)** — uses Gemini's official OpenAI-compatible endpoint (`gemini-3.5-flash-lite` by default).
3. **Anthropic (optional)** — uses Claude Messages API tool use when `anthropic` is installed and `ANTHROPIC_API_KEY` is configured.
4. **Mock offline mode (`--provider mock`)** — deterministically invokes the **real** `fs_tools.py` functions and displays the full tool-calling trace so you can test or demo without an API key.

## Setup Instructions

```bash
cd llm-file-assistant

# 1. (Optional) Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure your API key
cp .env.example .env   # On Windows PowerShell: Copy-Item .env.example .env
# Edit .env and set OPENAI_API_KEY (or ANTHROPIC_API_KEY)
```

*(Optional)* If you want to use Anthropic Claude instead of OpenAI, uncomment `anthropic` in `requirements.txt` and run `pip install anthropic`.

## Usage Examples

### Interactive Mode
```bash
python llm_file_assistant.py
```

### Single Query Mode
```bash
python llm_file_assistant.py --query "Read all resumes in the resumes folder"
python llm_file_assistant.py --query "Find resumes mentioning Python experience"
python llm_file_assistant.py --query "Create a summary file for resume_john_doe.pdf"
```

### Run All Assignment Example Queries
```bash
# With live OpenAI API (uses .env)
python llm_file_assistant.py --run-examples

# Offline demo mode (no API key required; still executes real tools!)
python llm_file_assistant.py --provider mock --run-examples
```

### Sample Tool-Call Trace Output
```text
=== Example 2: Find resumes mentioning Python experience ===
  [Tool Call]   list_files({"directory": "resumes"})
  [Tool Result] Returned 8 file(s): resume_arjun_patel.pdf, resume_david_kim.txt, ...
  [Tool Call]   search_in_file({"filepath": "resumes/resume_john_doe.pdf", "keyword": "Python"})
  [Tool Result] Searched resume_john_doe.pdf for 'Python': 4 match(es)
  ...
```

## Running Tests

```bash
pytest -v
```

## Regenerating Sample Resumes

```bash
python scripts/generate_sample_resumes.py
```

## 2–3 Minute Demo Video Guide

When recording your submission video, follow this quick flow:
1. **0:00–0:30 — Project Overview:** Show the folder structure (`fs_tools.py`, `llm_file_assistant.py`, `resumes/` with PDF, DOCX, and TXT files).
2. **0:30–1:00 — Tool Unit Tests:** Run `pytest -v` to show all core tools passing (PDF/DOCX/TXT reading, DOCX table extraction, extension filtering, nested directory creation, case-insensitive search, error handling).
3. **1:00–2:20 — Live LLM Tool Calling:** Run `python llm_file_assistant.py --run-examples` (or ask each query interactively) to highlight `[Tool Call]` and `[Tool Result]` logs across:
   - `"Read all resumes in the resumes folder"`
   - `"Find resumes mentioning Python experience"`
   - `"Create a summary file for resume_john_doe.pdf"`
4. **2:20–2:45 — Generated Output:** Open `output/summary_resume_john_doe.md` to confirm the file was created programmatically with accurate extracted information.

## Submission Checklist

- [x] `fs_tools.py` with `read_file`, `list_files`, `write_file`, and `search_in_file`
- [x] `llm_file_assistant.py` with structured LLM tool-calling loop
- [x] `requirements.txt` and `.env.example`
- [x] 8 sample resumes across PDF, DOCX, and TXT
- [x] `README.md` with setup and usage instructions
- [x] Automated `pytest` test suite
- [ ] Record 2–3 minute demo video and add video link here
- [ ] Push folder to GitHub and submit repository link

