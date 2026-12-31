# AGENTS.md

## Project Purpose

Convert poorly formatted ebooks (EPUB, PDF-derived EPUB, HTML, Markdown, Calibre formats, URLs) into clean, margin-safe PDFs using deterministic Python algorithms with optional LLM assistance. Target: programming and technical books.

## Current State (as of latest commit)

- **Branch:** `origin/master`, working tree clean
- **Latest commit:** `187c190 test: add conversion quality validation tests`
- **Version:** 0.3.0
- **Test count:** ~199 passing (run all test files individually — `pytest tests/` directory collection is flaky; pass individual files)
- **Coverage:** ~66% overall; key modules: docx.py 61%, odt.py 77%, pipeline.py 76%, agent.py 79%, llm.py 83%

## Completed Work

### Phase 3 — LLM/Agent Integration (DONE)
- LLM configuration system: configurable provider/model via **CLI options**, **environment variables**, and **TOML config file**
- Default probe order (basalt:18080 with `qwen4-stp-2` first, basalt:8080 second, ollama:11434, strata:8090)
- `EBOOK2PDF_API_URL`, `EBOOK2PDF_API_MODEL`, `EBOOK2PDF_API_KEY`, `EBOOK2PDF_OLLAMA_URL` env vars
- CLI options: `--llm-api-url`, `--llm-api-key`, `--llm-model`, `--ollama-url` on `convert` and `fetch`
- Precedence: **CLI > env > TOML > defaults**
- TOML config searched at `./ebook2pdf.toml`, `~/.config/ebook2pdf/ebook2pdf.toml`, `~/.ebook2pdf.toml`
- Agentic repair pass (`--agent`) with skill-guided JSON decisions
- LLM title-repair pass (`--llm`) for suspicious headings
- All LLM code has comprehensive tests: probe order, overrides, malformed JSON, empty candidates, unreachable servers, prompt trimming

### Phase 5 — Test Coverage / CI Hardening (DONE)
- GitHub Actions CI workflow (`.github/workflows/ci.yml`): test + deb build on push/PR to master
- Test files: `test_llm_config.py` (config verification), `test_conversion_quality.py` (output validation), `test_exporters.py` (math/alignment), `test_cli.py` (LLM/agent integration)
- MathML equation support: block equations centered, inline math in text, no LaTeX annotation duplicates (DOCX + ODT)
- Heading/title alignment: title=center, headings=left, body=justified
- Multi-page HTML fetch fix (removed blanket `.html`→single-page rule)
- Deb package builds via `dpkg-buildpackage -us -uc -b`

### Export Formats (DONE)
- PDF (default), EPUB, HTML, ODT, DOCX, Typst, LaTeX
- Styles: Manning (default), O'Reilly, Packt, BPB, Rheinwerk, Wiley, CRC, IOP, Leanpub, Zavora
- Auto style detection from publisher/title metadata

## Architecture Overview

```
src/ebook2pdf/
  cli.py            Typer CLI — convert, fetch, agent, inspect, verify, roundtrip, doctor, userguide, gui, mcp
  pipeline.py       ingest -> optional LLM/agent -> render -> verify; batch runner; ConvertOptions dataclass
  model.py          Book/Chapter/CodeBlock data model
  config.py         Style/Engine/PageSize enums; LLMSettings/LLMServer config; find_toml_config/load_llm_settings
  llm.py            LLMClient — server probing, chat, title repair; LLMStatus/ResolvedLLM dataclasses
  agent.py          AgentReviewer — skill-guided JSON repair pass
  skill.py          locate/load ebook2pdf skill from ~/.config/opencode/skills/ebook2pdf/
  ingest/           format detection, EPUB/HTML/Markdown/Calibre readers
  ingest/repair.py  PDF-derived EPUB reconstruction (class_s9→code, ●→bullets)
  render/           HTML/TOC, style CSS, WeasyPrint, attachments
  exporters/        write_docx, write_odt, write_epub, write_html, write_typst, write_latex
  verify.py         margin/media checks
  roundtrip.py      source vs PDF coverage (text + code)
  styles/           ten template stylesheets
tests/              unit, repair, render, round-trip, CLI, conversion quality tests
```

## Key Commands (mise + uv flow)

```bash
mise install              # uv sync
mise run test             # uv run pytest (pass individual test files)
mise run test-cov         # uv run pytest --cov=ebook2pdf --cov-report=term-missing
mise run lint             # uv run ruff check src tests
mise run fmt              # uv run ruff format src tests
mise run fmt --check      # format check
mise run typecheck        # uv run mypy src
mise run deb              # dpkg-buildpackage -us -uc -b
mise run doctor           # environment report including LLM reachability
mise run roundtrip -- book.epub   # round-trip task
mise run clean
```

### Running Tests

Pytest directory collection is flaky — **pass individual test files**:

```bash
uv run pytest tests/test_llm.py tests/test_llm_config.py tests/test_conversion_quality.py \
    tests/test_cli.py tests/test_exporters.py tests/test_agent.py tests/test_verify.py \
    tests/test_roundtrip.py tests/test_style_detect.py tests/test_basic.py \
    tests/test_repair_and_render.py tests/test_detect_and_text.py tests/test_html_dir.py \
    tests/test_learning.py tests/test_output_alignment.py tests/test_progress.py \
    tests/test_fetch.py -q
```

Clear caches if collection fails:
```bash
rm -rf .pytest_cache tests/__pycache__ src/ebook2pdf/__pycache__
```

### LLM Configuration (for downstream agents)

The `LLMSettings` dataclass in `src/ebook2pdf/config.py` holds:
- `api_key`, `api_url`, `model`, `ollama_url`, `timeout`, `servers`

Loading precedence: **CLI options > environment variables > TOML config > defaults**.

Default probe order (`DEFAULT_SERVERS`):
1. Basalt `127.0.0.1:18080/v1` — model `qwen4-stp-2` (this host's setup)
2. Basalt `127.0.0.1:8080/v1` — auto-detect model
3. Ollama `127.0.0.1:11434/v1` — auto-detect model
4. Strata `127.0.0.1:8090/v1` — auto-detect model

TOML config example (`ebook2pdf.toml`):
```toml
[llm]
api_url = ""
api_key = ""
model = ""
ollama_url = "http://127.0.0.1:11434"
timeout = 60.0

[[llm.servers]]
name = "basalt-host"
url = "http://127.0.0.1:18080/v1"
model = "qwen4-stp-2"

[[llm.servers]]
name = "basalt-default"
url = "http://127.0.0.1:8080/v1"

[[llm.servers]]
name = "ollama"
url = "http://127.0.0.1:11434/v1"

[[llm.servers]]
name = "strata"
url = "http://127.0.0.1:8090/v1"
```

## Deb Packaging

Build: `mise run deb` or `dpkg-buildpackage -us -uc -b`
Install: `sudo dpkg -i ../ebook2pdf_0.3.0_all.deb`
Package path: `/home/sysadmin/Projects/00-local/ebook2pdf/../ebook2pdf_0.3.0_all.deb`

## Pending Work / Next Steps

1. **CI** — green on push to master: the test job passes (python-docx declared, Qt GUI tests skip cleanly on headless runners lacking libEGL, COLUMNS forced wide for stable help assertions) and the deb job verifies system deps against debian/control Build-Depends
2. **Coverage improvement** — remaining lowest modules: `qt_gui.py` (70% local; skipped on CI runners), `exporters/typst.py` (79%), `exporters/odt.py` (82%), `ingest/repair.py` (85%), `gui.py` (75%), `ingest/__init__.py` (92%), `ingest/calibre.py` (93%)
3. **GUI** — `qt_gui.py` (70%) and `gui.py` (75%) have partial coverage; optional PySide6 frontend
4. **MCP server** — `mcp_server.py` (77%) has partial coverage via `test_mcp.py` (requires `mcp` extra)

## Coverage Summary (as of this commit)

Total: 78% (up from ~67%)

Key module improvements:
- `ingest/repair.py`: 57% → 85% (`tests/test_repair.py`)
- `mcp_server.py`: 0% → 77% (`tests/test_mcp.py`, requires `mcp` extra)
- `gui.py`: 0% → 75% (`tests/test_gui_backend.py`, `tests/test_gui.py`)
- `qt_gui.py`: 0% → 70% (`tests/test_qt_gui.py`)
- `ingest/calibre.py`: 21% → 93% (`tests/test_calibre.py`)
- `ingest/__init__.py`: 52% → 92% (`tests/test_ingest_init.py`)
- `exporters/latex.py`: 70% → 92% (`tests/test_latex.py`)
- `exporters/typst.py`: 68% → 79% (`tests/test_typst.py`)
- `exporters/odt.py`: 78% → 82% (added tests in `tests/test_exporters.py`)

## Important Context

- All commits pushed to `origin/master`; host reinstalled after each change
- The live basalt server on this host runs at `127.0.0.1:18080` with model `qwen4-stp-2`
- EBOOK2PDF_API_KEY, EBOOK2PDF_API_URL, EBOOK2PDF_API_MODEL env vars supported
- Deterministic pipeline stands alone; LLM/agent are optional and skipped gracefully when unreachable
- Round-trip testing validates text/code survival through PDF conversion

## Relevant Files for Changes

- `src/ebook2pdf/config.py` — LLM settings, TOML loading, defaults
- `src/ebook2pdf/llm.py` — LLM client, probing, chat, title repair
- `src/ebook2pdf/pipeline.py` — conversion pipeline, `_llm_settings_from_options`
- `src/ebook2pdf/cli.py` — CLI commands and options
- `src/ebook2pdf/exporters/docx.py` — DOCX export with MathML/alignment
- `src/ebook2pdf/exporters/odt.py` — ODT export with MathML/alignment
- `tests/test_llm_config.py` — LLM config verification tests
- `tests/test_conversion_quality.py` — output validation tests
- `.github/workflows/ci.yml` — CI workflow
- `README.md` — full user guide including LLM configuration section
