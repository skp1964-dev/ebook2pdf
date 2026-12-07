# ebook2pdf MCP tutorial

A hands-on guide to driving the complete ebook2pdf pipeline from an MCP host
such as OpenCode or Claude Desktop.

The short version:

```text
You speak to the host. The host calls ebook2pdf tools. ebook2pdf does the
deterministic work and returns JSON. The host explains the result.
```

---

## 1. What MCP integration gives you

ebook2pdf has three front ends:

| Front end | Best for |
|-----------|----------|
| CLI | Scripts, repeatable commands, CI |
| GUI | Interactive selection and batch conversion |
| MCP server | Letting an agent inspect, convert, verify and iterate in a conversation |

MCP (Model Context Protocol) is the bridge between an agent host and
ebook2pdf. The host owns the conversation and the tool loop. ebook2pdf exposes
small, typed operations and never embeds a second agent loop.

```mermaid
flowchart LR
    You["You"] --> Host["MCP host<br/>OpenCode / Claude Desktop"]
    Host -->|"stdio JSON-RPC"| Server["ebook2pdf mcp"]
    Server --> Pipeline["deterministic pipeline"]
    Pipeline --> Ingest["ingest + repair"]
    Pipeline --> Render["render with WeasyPrint"]
    Pipeline --> Verify["verify + round-trip"]
    Render --> PDF["PDF"]
    Verify --> Report["JSON report"]
    Report --> Host
    Host --> You
```

### What the agent can do

- Discover supported formats and environment health.
- Inspect a book without rendering it.
- Read a chapter to see the actual text.
- Convert one book or a batch of books.
- Verify margins on any PDF.
- Measure source-to-PDF text and code coverage.
- Pass feedback from a previous run into the repair agent.

### What the agent cannot do

- Rewrite body prose.
- Change the stylesheet, margins or page geometry.
- Bypass the deterministic pipeline.
- Silently overwrite an existing PDF (`force` is required).

---

## 2. Install and verify

### From a source checkout

```bash
cd /path/to/ebook2pdf
uv sync --extra mcp
uv run ebook2pdf doctor
```

The important line is:

```text
MCP server            OK     mcp available
```

If it says `optional — uv sync --extra mcp`, the MCP dependency is missing.

### From an installed package

```bash
pip install 'ebook2pdf[mcp]'
# or
uv pip install 'ebook2pdf[mcp]'
ebook2pdf doctor
```

### Optional external tools

| Tool | Needed for | Check |
|------|------------|-------|
| Calibre | MOBI/AZW3/PDF/DOCX/etc. imports | `ebook-convert --version` |
| Pandoc | Optional DOCX path | `pandoc --version` |
| PySide6 | Preferred GUI, not MCP | `ebook2pdf doctor` |
| A model endpoint | Agentic repair | `ebook2pdf doctor` |

MCP itself needs none of these. The tools report what is missing when you try
to use a format or feature that depends on them.

### About `ebook2pdf mcp`

```bash
ebook2pdf mcp
```

This starts a **stdio** server and blocks. It is normally launched by the MCP
host, not by hand. You can run it directly to confirm that it starts, then stop
it with `Ctrl+C`.

Standard output is reserved for JSON-RPC. Diagnostics go to standard error. Do
not add `print()` calls to the server; they would corrupt the protocol.

---

## 3. Connect an MCP host

### 3.1 OpenCode

On a current OpenCode installation, the easiest path is the built-in command:

```bash
opencode mcp add ebook2pdf --global -- ebook2pdf mcp
opencode mcp list
```

The list should show:

```text
✓ ebook2pdf             connected
```

If you are running from a source checkout and `ebook2pdf` is not on `PATH`,
use the absolute virtualenv script:

```bash
opencode mcp add ebook2pdf --global -- \
  /home/sysadmin/Projects/00-local/ebook2pdf/.venv/bin/ebook2pdf mcp
```

You can also edit the configuration directly. On this machine OpenCode reads
`~/.config/opencode/mcp.json`:

```json
{
  "mcpServers": {
    "ebook2pdf": {
      "type": "local",
      "command": ["ebook2pdf", "mcp"]
    }
  }
}
```

Some OpenCode versions use `opencode.jsonc` with a nested `mcp.servers` object:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "ebook2pdf": {
        "type": "local",
        "command": ["ebook2pdf", "mcp"]
      }
    }
  }
}
```

Older configurations may use `enabled`; current configurations use `disabled`
to opt out. Omitting both means enabled.

Restart OpenCode or start a new session after changing the configuration.

### 3.2 Claude Desktop

Edit the Claude Desktop configuration file:

| OS | Path |
|----|------|
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Windows | `%APPDATA%\Claude\claude_desktop_config.json` |
| Linux | `~/.config/Claude/claude_desktop_config.json` |

Add:

```json
{
  "mcpServers": {
    "ebook2pdf": {
      "command": "/absolute/path/to/ebook2pdf",
      "args": ["mcp"]
    }
  }
}
```

Restart Claude Desktop completely.

### 3.3 Any other host

Use these settings:

| Setting | Value |
|---------|-------|
| Transport | stdio |
| Command | `ebook2pdf` (or an absolute path) |
| Arguments | `mcp` |
| Environment | Optional `EBOOK2PDF_*` variables |

### 3.4 Verify the connection

Ask the host:

```text
Use the ebook2pdf tools to list supported formats and run the environment
health check. Summarise anything that is missing.
```

If the host has connected correctly, it will call `list_formats` and `doctor`.
You normally never type a tool name yourself; describe the task and let the
host choose.

Tool names may be prefixed by the host, for example
`ebook2pdf_inspect_book` or `mcp__ebook2pdf__inspect_book`. They are the same
tools described below.

---

## 4. Tool reference

### Signatures at a glance

| Tool | Required | Optional |
|------|----------|----------|
| `list_formats` | — | — |
| `doctor` | — | — |
| `skill_info` | — | — |
| `inspect_book` | `source` | — |
| `read_chapter` | `source` | `chapter=1`, `max_chars=8000` |
| `convert_book` | `source` | `output`, `style="auto"`, `page_size="A4"`, `toc_depth=2`, `attachments=false`, `verify=true`, `force=false`, `agent=false`, `agent_prompt=""` |
| `convert_batch` | `sources` | `output_dir`, same conversion options, `fail_fast=false` |
| `verify_pdf` | `pdf` | `top_cm=2.35`, `bottom_cm=2.35`, `left_cm=2.0`, `right_cm=2.0`, `strict_media=true` |
| `roundtrip_book` | `source` | `output`, `style="auto"`, `min_text=0.95`, `min_code=0.90` |

There is also one resource:

```text
ebook2pdf://userguide
```

It returns the packaged complete user guide.

---

### 4.1 `list_formats`

Returns every accepted extension and how it is handled.

```json
{
  "epub": "EPUB (native)",
  "html": "HTML (native)",
  "md": "Markdown (native)",
  "mobi": "Mobipocket (via Calibre)",
  "pdf": "PDF (reflow via Calibre; lossy)"
}
```

The real response contains 18 entries. Use it before telling a user that a
format is unsupported.

---

### 4.2 `doctor`

Returns a list of environment checks.

```json
[
  {"name": "Python", "ok": true, "detail": "3.12.16"},
  {"name": "WeasyPrint", "ok": true, "detail": "70.0"},
  {"name": "Calibre ebook-convert", "ok": true, "detail": "/usr/bin/ebook-convert"},
  {"name": "MCP server", "ok": true, "detail": "mcp available"},
  {"name": "Agent skill", "ok": true, "detail": "/home/you/.config/opencode/skills/ebook2pdf/SKILL.md"}
]
```

`ok: false` is not automatically fatal. A missing Calibre only matters for
Calibre-only formats; a missing model only matters when `agent=true`.

---

### 4.3 `skill_info`

Shows which repair-agent guide will be loaded.

```json
{
  "source": "/home/you/.config/opencode/skills/ebook2pdf/SKILL.md",
  "fallback": false,
  "chars": 38549
}
```

If `fallback` is `true`, the packaged `AGENT_GUIDE.md` is in use. Set
`EBOOK2PDF_SKILL_PATH` to point at a custom guide.

---

### 4.4 `inspect_book`

Reads a book without rendering it.

```json
{
  "source": "/books/fastapi.epub"
}
```

Response:

```json
{
  "title": "Build Web Applications with FastAPI, React, and MongoDB",
  "author": "Katie Millie",
  "language": "en",
  "format": "epub",
  "chapters": [
    {"label": "Chapter 1", "title": "Getting Started", "chars": 12034},
    {"label": "Chapter 2", "title": "Routing", "chars": 18330}
  ],
  "cover": "/tmp/ebook2pdf-inspect-abc/assets/cover.jpg",
  "warnings": [],
  "kind": "epub"
}
```

Notes:

- `source` may be a file, a directory of HTML, or an `http(s)` URL.
- The temporary extraction directory is removed before the call returns.
- `cover` is a temporary path and may no longer exist; do not show it to users
  as a durable file.
- `warnings` describes extraction problems, not PDF layout problems.

Use `inspect_book` before converting an unfamiliar file.

---

### 4.5 `read_chapter`

Returns the plain text of one chapter so the agent can judge headings, code and
structure.

```json
{
  "source": "/books/fastapi.epub",
  "chapter": 2,
  "max_chars": 4000
}
```

Response:

```json
{
  "chapter": 2,
  "label": "Chapter 2",
  "title": "Routing",
  "text": "Routing ...",
  "truncated": false,
  "chars": 18330
}
```

Rules:

- `chapter` is 1-based.
- `max_chars` is clamped to 500–20000. The default is 8000.
- `truncated` tells you whether text was cut.
- Invalid chapter numbers raise a descriptive tool error.

This is the tool to use when a user says “look at the book and tell me what is
wrong” rather than “convert it”.

---

### 4.6 `convert_book`

Converts one book to PDF.

```json
{
  "source": "/books/fastapi.epub",
  "output": "/books/fastapi.pdf",
  "style": "auto",
  "page_size": "A4",
  "toc_depth": 2,
  "attachments": false,
  "verify": true,
  "force": false,
  "agent": false,
  "agent_prompt": ""
}
```

Only `source` is required.

| Parameter | Values | Meaning |
|-----------|--------|---------|
| `output` | path | Destination PDF. Omit to write beside the source. |
| `style` | `auto`, `manning`, `oreilly`, `packt`, `bpb`, `rheinwerk`, `wiley`, `crc`, `iop`, `leanpub`, `zavora` | Page style. `auto` detects the publisher and falls back to Manning. |
| `page_size` | `A4`, `Letter`, `Legal` | Paper size. |
| `toc_depth` | 1–3 | Depth of generated contents. Out-of-range values are clamped. |
| `attachments` | boolean | Embed each code block as a file plus a ZIP. |
| `verify` | boolean | Run margin/media verification after rendering. |
| `force` | boolean | Overwrite an existing PDF. |
| `agent` | boolean | Run the skill-guided repair agent. |
| `agent_prompt` | text | Extra guidance/feedback; implies `agent=true`. |

Example response:

```json
{
  "ok": true,
  "style": "oreilly",
  "style_auto": true,
  "pdf": "/books/fastapi.pdf",
  "pages": 412,
  "toc_entries": 87,
  "code_blocks": 214,
  "elapsed": 18.42,
  "warnings": [],
  "verification": {
    "ok": true,
    "summary": "PDF: /books/fastapi.pdf\n  pages: 412\n ...\nRESULT: OK",
    "media_outside": 0,
    "images_outside": 0,
    "drawings_outside": 0,
    "pages_with_media_outside": [],
    "equation_labels_checked": 0,
    "equation_issues": 0
  },
  "book": {
    "title": "Build Web Applications with FastAPI, React, and MongoDB",
    "author": "Katie Millie",
    "format": "epub",
    "chapters": [
      {"label": "Chapter 1", "title": "Getting Started", "chars": 12034}
    ],
    "warnings": []
  }
}
```

Field notes:

- `ok` is `true` on success. Failures are MCP tool errors, not `ok: false`.
- `pages` includes the title page and contents.
- `toc_entries` is the number of generated contents entries.
- `code_blocks` is the number of code blocks seen by the renderer.
- `elapsed` is wall-clock seconds.
- `warnings` may include agent decisions and extraction notes.
- `verification` is present when `verify=true`.
- `style_auto` is `true` when the layout was inferred rather than supplied via
  `style`. Use the reported `style` to retry explicitly with another template.

If `output` is omitted, the destination is the source path with `.pdf`
(`/books/fastapi.epub` → `/books/fastapi.pdf`). For a URL, it is the current
working directory plus the URL stem. For a directory, it is
`<directory>.pdf`.

---

### 4.7 `convert_batch`

Converts several books sequentially.

```json
{
  "sources": [
    "/books/a.epub",
    "/books/b.mobi",
    "/books/c.md"
  ],
  "output_dir": "/books/out",
  "style": "auto",
  "page_size": "A4",
  "toc_depth": 2,
  "attachments": false,
  "verify": true,
  "force": false,
  "fail_fast": false,
  "agent": false,
  "agent_prompt": ""
}
```

Response:

```json
{
  "ok": true,
  "succeeded": 2,
  "failed": 0,
  "elapsed": 0.15,
  "items": [
    {
      "source": "/books/a.epub",
      "output": "/books/out/a.pdf",
      "ok": true,
      "error": "",
      "pages": 3,
      "elapsed": 0.08
    },
    {
      "source": "/books/b.mobi",
      "output": "/books/out/b.pdf",
      "ok": true,
      "error": "",
      "pages": 3,
      "elapsed": 0.07
    }
  ]
}
```

Notes:

- `ok` is `true` only when every item succeeded.
- `error` is an empty string on success, otherwise the failure message.
- Without `output_dir`, each PDF is written beside its source.
- With `output_dir`, duplicate stems become `name-2.pdf`, `name-3.pdf`.
- `fail_fast=true` stops at the first failure.
- `agent_prompt` applies to **every** book in the batch. For book-specific
  feedback, convert books one at a time.

---

### 4.8 `verify_pdf`

Checks text and media against margins on any PDF, whether or not ebook2pdf
created it.

```json
{
  "pdf": "/books/fastapi.pdf",
  "top_cm": 2.35,
  "bottom_cm": 2.35,
  "left_cm": 2.0,
  "right_cm": 2.0,
  "strict_media": true
}
```

Response:

```json
{
  "ok": true,
  "pages": 3,
  "media_outside": 0,
  "images_outside": 0,
  "drawings_outside": 0,
  "pages_with_media_outside": [],
  "equation_labels_checked": 0,
  "equation_issues": 0,
  "below_bottom": 0,
  "beyond_right": 0,
  "beyond_left": 0,
  "toc_pages": [2],
  "summary": "PDF: /books/fastapi.pdf\n ...\nRESULT: OK"
}
```

Interpretation:

- `below_bottom` — text spans below the bottom margin.
- `beyond_right` / `beyond_left` — text outside the side margins.
- `media_outside` — images or drawings outside the text box.
- `images_outside` / `drawings_outside` — the same overflow split by kind.
- `pages_with_media_outside` — affected page numbers.
- `equation_labels_checked` — standalone equation numbers inspected.
- `equation_issues` — equations or numbers not centred/right-aligned.
- `toc_pages` — pages detected as contents pages.
- `strict_media=false` relaxes media checks for decorative full-page images.

If you are diagnosing a PDF that ebook2pdf produced, the `verification` block in
`convert_book` already contains this information.

---

### 4.9 `roundtrip_book`

Converts a book to a temporary PDF and compares source text/code with the text
extracted from the PDF.

```json
{
  "source": "/books/fastapi.epub",
  "style": "auto",
  "min_text": 0.95,
  "min_code": 0.90
}
```

Response:

```json
{
  "ok": true,
  "pdf": null,
  "text_coverage": 1.0,
  "code_coverage": 1.0,
  "missing_tokens": [],
  "missing_code": [],
  "summary": "round-trip: text=100.0% code=100.0% (274 source chars, 461 PDF chars, 1 code blocks)"
}
```

Notes:

- When `output` is omitted, the temporary PDF is deleted and `pdf` is `null`.
- Pass `output` when you want to keep the PDF used for the measurement.
- `ok` is based on the two thresholds.
- Coverage is at most 1.0. The PDF can contain more characters than the source
  because it adds page numbers, running headers and a title page; that is why
  `pdf_chars` can exceed `source_chars`.
- Missing tokens are normal for decorative text, hidden source content or
  image-only pages; investigate large drops, not tiny ones.

---

### 4.10 `ebook2pdf://userguide`

Read the resource to get the complete packaged user guide, including CLI
options and layout details that the MCP tools do not expose.

---

## 5. Guided tutorials

### Tutorial 1 — first contact

**You**

```text
Use ebook2pdf to list the supported formats and check whether the environment
is healthy. Tell me what is optional.
```

**What the host does**

1. `list_formats()`
2. `doctor()`

**Expected answer shape**

```text
18 formats are supported. EPUB, HTML, Markdown and XHTML are native. MOBI,
AZW3, PDF and DOCX require Calibre. Calibre and Pandoc are present. The MCP
server and the repair skill are available. A model endpoint is configured.
```

If the host says it cannot find the tools, go back to section 3.

---

### Tutorial 2 — inspect before converting

Converting is the expensive step. Inspect first.

**You**

```text
Inspect /books/fastapi.epub and read the first chapter. Does the structure look
sane, or did the extractor damage it?
```

**Tool calls**

```json
{"source": "/books/fastapi.epub"}
```

```json
{"source": "/books/fastapi.epub", "chapter": 1, "max_chars": 4000}
```

**What to look for**

| Symptom in `read_chapter` | Likely cause | Next step |
|---------------------------|--------------|-----------|
| Every code line is its own paragraph | PDF-derived EPUB | The repair pass will group it. |
| Headings look like ordinary paragraphs | Heading classes were lost | Consider `agent=true`. |
| `●` bullets | Extractor signature | The repair pass handles them. |
| Very short chapter text | Source truncation | Conversion cannot restore it; warn the user. |
| `warnings` mentions missing images | Broken EPUB | Proceed, but expect missing figures. |

**Expected answer shape**

```text
The book has 14 chapters and the first chapter has 12k characters. The
structure looks like a normal publisher EPUB: headings and code blocks are
present. No repair is needed; conversion with defaults is appropriate.
```

---

### Tutorial 3 — your first conversion

**You**

```text
Convert /books/fastapi.epub to PDF next to the source.
```

**Tool call**

```json
{"source": "/books/fastapi.epub"}
```

Because `output` and `force` are omitted, the PDF is written to
`/books/fastapi.pdf` and an existing file is not overwritten.

**Expected answer shape**

```text
Created /books/fastapi.pdf — 412 pages, 87 contents entries, 214 code blocks,
verified OK in 18.4 seconds.
```

If the file already exists, the tool returns an error such as:

```text
Error executing tool convert_book: Output already exists: /books/fastapi.pdf
(pass --force or force=true to overwrite)
```

Ask the user before setting `force=true`.

---

### Tutorial 4 — choose layout and destination

**You**

```text
Convert /books/fastapi.epub to /books/out/fastapi.pdf using the O'Reilly
style, Letter paper, a three-level contents, and overwrite if it exists.
```

**Tool call**

```json
{
  "source": "/books/fastapi.epub",
  "output": "/books/out/fastapi.pdf",
  "style": "oreilly",
  "page_size": "Letter",
  "toc_depth": 3,
  "force": true
}
```

Notes:

- `toc_depth` is clamped to 1–3.
- Invalid style or page size values produce a descriptive error.
- The output directory is created if needed.
- `auto` is the default; it selects Manning, O’Reilly, Packt, BPB, Rheinwerk,
  Wiley, CRC Press, IOP Publishing, Leanpub or Zavora from publisher/title/path
  metadata and falls back to Manning.

---

### Tutorial 5 — embed code attachments

**You**

```text
Convert the book and embed every code block as a saveable file.
```

**Tool call**

```json
{
  "source": "/books/fastapi.epub",
  "output": "/books/fastapi.pdf",
  "attachments": true,
  "force": true
}
```

The PDF gains one attachment per code block plus a ZIP index. The `code_blocks`
field in the response tells you how many were embedded.

Warning to pass on to the user: attachments embed the book's source code in the
PDF. Review that before distributing the file.

---

### Tutorial 6 — agentic repair and feedback from a previous run

This is the workflow that motivated MCP integration.

#### What the agent can change

Only ambiguous items:

- suspicious chapter/section titles
- unknown code-language labels
- paragraphs that strongly look like code

It cannot rewrite body prose, styles, margins or page setup.

#### Prerequisites

```bash
ebook2pdf doctor
```

Look for `Agent skill OK` and `LLM model OK`. If no model is reachable, the
conversion still succeeds but records a warning and skips the agent pass.

#### Step 1 — inspect and read

```text
Inspect /books/fastapi.epub and read the chapter with the odd headings.
```

The host calls `inspect_book`, sees the chapter list, then calls
`read_chapter`. Suppose it finds:

```text
Key  Features
Install ing the Tool
```

and a block of short lowercase lines that are really code.

#### Step 2 — convert with feedback

**You**

```text
Convert it with the repair agent. Feedback:
- "Key  Features" should be "Key Features".
- "Install ing the Tool" should be "Installing the Tool".
- Short lowercase lines in chapter 2 are code, not prose.
```

**Tool call**

```json
{
  "source": "/books/fastapi.epub",
  "output": "/books/fastapi.pdf",
  "agent": true,
  "agent_prompt": "Feedback from the previous run:\n- \"Key  Features\" should be \"Key Features\".\n- \"Install ing the Tool\" should be \"Installing the Tool\".\n- Short lowercase lines in chapter 2 are code, not prose.",
  "force": true
}
```

The feedback is sent with the ambiguous candidates and is authoritative for
those candidates. It is not a licence to rewrite prose.

Example response `warnings`:

```json
[
  "agent: 1 candidates, 1 applied, 0 skipped; skill=/home/you/.config/opencode/skills/ebook2pdf/SKILL.md",
  "agent fix: Key  Features -> Key Features"
]
```

#### Step 3 — verify and report

```json
{"pdf": "/books/fastapi.pdf"}
```

Then tell the user:

```text
Applied 1 heading fix. The PDF is 412 pages and passed margin verification.
The remaining lowercase block was left as prose because the model did not
classify it as code; add a more explicit instruction and rerun if needed.
```

#### Step 4 — iterate

Feedback can correct a previous agent decision:

```json
{
  "source": "/books/fastapi.epub",
  "output": "/books/fastapi.pdf",
  "agent": true,
  "agent_prompt": "The previous run left the short lowercase block in chapter 2 as prose. It is code. The heading \"Install ing the Tool\" is already fixed; do not change it again.",
  "force": true
}
```

Keep feedback specific. “Make it better” gives the model nothing to check.

#### Batch caveat

`convert_batch` applies the same `agent_prompt` to every book. If feedback is
book-specific, call `convert_book` once per book.

---

### Tutorial 7 — batch conversion

**You**

```text
Convert every book in /books/in into /books/out. Keep going if one fails.
```

The host must supply the file list; MCP tools do not expand globs.

**Tool call**

```json
{
  "sources": [
    "/books/in/fastapi.epub",
    "/books/in/react.mobi",
    "/books/in/mongodb.md"
  ],
  "output_dir": "/books/out",
  "verify": true,
  "fail_fast": false
}
```

**Expected answer shape**

```text
2 of 3 converted. /books/out/fastapi.pdf and /books/out/react.pdf are ready.
/books/in/mongodb.md failed: Unsupported format ... . The other books were
not affected.
```

Inspect the `items` array to explain per-book failures. `ok` is false when any
item failed, even if others succeeded.

If two sources have the same stem, the second becomes `name-2.pdf`.

---

### Tutorial 8 — quality gates

#### Verify margins

**You**

```text
Check /books/fastapi.pdf for text or images outside the margins.
```

**Tool call**

```json
{"pdf": "/books/fastapi.pdf"}
```

Expected:

```json
{
  "ok": true,
  "pages": 412,
  "media_outside": 0,
  "below_bottom": 0,
  "beyond_right": 0,
  "beyond_left": 0
}
```

If the counts are non-zero, quote the counts and the `summary`; do not guess
which page is wrong. `verify_pdf` returns aggregate counts, not page numbers.

#### Custom margins

```json
{
  "pdf": "/books/fastapi.pdf",
  "top_cm": 2.0,
  "bottom_cm": 2.0,
  "left_cm": 1.8,
  "right_cm": 1.8
}
```

This is useful when checking a PDF produced elsewhere.

#### Round-trip coverage

**You**

```text
Measure how much of the source text and code made it into the PDF.
```

**Tool call**

```json
{
  "source": "/books/fastapi.epub",
  "min_text": 0.95,
  "min_code": 0.90
}
```

Expected:

```json
{
  "ok": true,
  "text_coverage": 1.0,
  "code_coverage": 1.0,
  "missing_tokens": [],
  "missing_code": []
}
```

If `missing_code` is large, check whether the code blocks were rendered as
prose. That is exactly the case the repair agent can help with. If
`missing_tokens` is large, the source may be truncated or image-only.

---

### Tutorial 9 — a complete session

A realistic transcript:

**You**

```text
Convert /books/fastapi.epub. The last run had a broken "Key  Features"
heading and left a short lowercase code block as prose in chapter 2. Use
O'Reilly style and verify the result.
```

**Host activity**

| Step | Tool | Result |
|------|------|--------|
| 1 | `inspect_book` | 14 chapters, EPUB, no extraction warnings |
| 2 | `read_chapter` (chapter 2, 4000 chars) | found the lowercase block and the heading |
| 3 | `convert_book` with `agent_prompt` | 412 pages, 1 heading fix |
| 4 | `verify_pdf` | `ok: true`, no media outside |
| 5 | `roundtrip_book` | text 99.4%, code 97.1% |

**Host answer**

```text
Created /books/fastapi.pdf with the O'Reilly style.

- Agent: 1 candidate, 1 applied. "Key  Features" became "Key Features".
- The chapter 2 lowercase block is now rendered as code.
- Margin verification passed: no text or media outside the page box.
- Round-trip: 99.4% text, 97.1% code coverage.

The PDF is 412 pages.
```

This is the intended division of labour: the host explains, ebook2pdf executes.

---

### Tutorial 10 — call the server from Python

You do not need a full agent host to automate the tools. This is a complete
stdio client:

```python
import asyncio
import json

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def payload(result):
    """Return the JSON payload, or raise the tool's error message."""
    if result.is_error:
        raise RuntimeError(result.content[0].text)
    return json.loads(result.content[0].text)


async def main() -> None:
    params = StdioServerParameters(
        command="ebook2pdf",       # or an absolute venv path
        args=["mcp"],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("Tools:", [tool.name for tool in tools.tools])

            info = payload(
                await session.call_tool(
                    "inspect_book", {"source": "/books/fastapi.epub"}
                )
            )
            print(info["title"], len(info["chapters"]), "chapters")

            chapter = payload(
                await session.call_tool(
                    "read_chapter",
                    {"source": "/books/fastapi.epub", "chapter": 2},
                )
            )
            print(chapter["title"], chapter["chars"], "chars")

            result = payload(
                await session.call_tool(
                    "convert_book",
                    {
                        "source": "/books/fastapi.epub",
                        "output": "/books/fastapi.pdf",
                        "style": "oreilly",
                        "force": True,
                    },
                )
            )
            print(result["pages"], "pages, verified:", result["verification"]["ok"])

            report = payload(
                await session.call_tool(
                    "roundtrip_book", {"source": "/books/fastapi.epub"}
                )
            )
            print(report["summary"])

            guide = await session.read_resource("ebook2pdf://userguide")
            print(guide.contents[0].text[:200])


if __name__ == "__main__":
    asyncio.run(main())
```

Run it with the optional MCP dependency available:

```bash
uv run python client.py
```

If `ebook2pdf` is not on `PATH`, use:

```python
params = StdioServerParameters(
    command="/home/you/Projects/ebook2pdf/.venv/bin/ebook2pdf",
    args=["mcp"],
)
```

The client owns the process. When the `async with` blocks exit, the server is
terminated.

---

### Tutorial 11 — debug with the MCP Inspector

The Inspector is useful when a host shows a connection but a tool behaves
unexpectedly.

Create a small launcher (the Inspector runs a file, and `mcp_server.py` uses
package-relative imports):

```python
# /tmp/e2p_mcp_launcher.py
from ebook2pdf.mcp_server import mcp

if __name__ == "__main__":
    mcp.run()
```

Run:

```bash
uv run mcp dev /tmp/e2p_mcp_launcher.py
```

Open the printed URL, paste the token, then:

1. `initialize`
2. `tools/list`
3. `inspect_book` with a small test file
4. `convert_book` with `force=false`

The Inspector shows the exact JSON schema, request and response. It installs
the npm Inspector on first use.

---

## 6. Recipes

### Convert every EPUB in a directory

The host cannot glob, so expand the list first:

```bash
python - <<'PY'
from pathlib import Path
print([str(p) for p in Path("/books/in").glob("*.epub")])
PY
```

Then pass that list to `convert_batch`.

### Convert a URL

```json
{"source": "https://example.com/book/", "output": "/books/example.pdf"}
```

The output defaults to the current working directory when `output` is omitted.

### Use the O'Reilly style

```json
{"source": "/books/fastapi.epub", "style": "oreilly"}
```

### Repair only, no feedback

```json
{"source": "/books/fastapi.epub", "agent": true}
```

`agent=true` implies the LLM pass. Feedback is optional.

### Feedback only (the prompt implies the agent)

```json
{
  "source": "/books/fastapi.epub",
  "agent_prompt": "Use British spelling in headings."
}
```

### Verify an existing PDF

```json
{"pdf": "/books/old.pdf"}
```

### Keep the round-trip PDF

```json
{
  "source": "/books/fastapi.epub",
  "output": "/books/fastapi-roundtrip.pdf"
}
```

### Read the complete guide

```text
ebook2pdf://userguide
```

---

## 7. Errors and troubleshooting

Tool failures are returned as MCP errors with a descriptive message, for
example:

```text
Error executing tool convert_book: Output already exists: /books/fastapi.pdf
(pass --force or force=true to overwrite)
```

| Message or symptom | Cause | Fix |
|--------------------|-------|-----|
| `MCP support is not installed` | Optional dependency missing | `uv sync --extra mcp` or `pip install 'ebook2pdf[mcp]'` |
| Host shows no `ebook2pdf` server | Wrong config file or stale process | Check `opencode mcp list`, restart the host, use an absolute path |
| `chapter must be between 1 and N` | Wrong 1-based chapter index | Call `inspect_book` first |
| `Output already exists` | `force=false` | Ask the user, then set `force=true` |
| `style must be one of: ...` | Bad `style` | Use `auto` or one of the ten template names |
| `page_size must be A4, Letter or Legal` | Bad `page_size` | Use one of those three |
| `Unsupported input: ...` | No native reader and no Calibre path | Install Calibre or convert the file first |
| `Calibre's 'ebook-convert' is required` | Calibre missing | Install Calibre or use EPUB/HTML/Markdown |
| `agent: ... skipped` warning | No reachable model | Run `doctor`, set `EBOOK2PDF_*` or start Ollama |
| Tool call times out | Long book conversion | Raise the host timeout, convert in smaller batches, inspect first |
| Garbled protocol / connection closed | Something wrote to stdout | Remove `print()` from server code; diagnostics go to stderr |

### About timeouts

A 400-page book can take tens of seconds. MCP hosts often have a per-tool
timeout. If conversions routinely time out:

1. Inspect first to learn the size.
2. Split the batch into smaller `convert_batch` calls.
3. Raise the host's per-server timeout if it supports one.

`convert_book` and `convert_batch` are synchronous; there is no progress
stream and no mid-conversion cancel.

---

## 8. What MCP does not expose

The MCP surface is intentionally smaller than the CLI. The following are
CLI-only:

- `--strict` verification failure.
- `--keep-work` and `--work-dir`.
- `--title`, `--author`, `--cover` overrides.

`--fail-fast` *is* exposed on `convert_batch`; single-book-only options are
not.

If a user needs one of these, use the CLI and keep the agent in an advisory
role:

```bash
ebook2pdf convert book.epub --title "Custom Title" --strict
```

Other limits:

- Batch conversion is sequential.
- `read_chapter` truncates at 20,000 characters.
- `inspect_book` uses a temporary extraction directory that is removed.
- The repair agent only changes ambiguous headings/labels/code-like paragraphs.
- The deterministic pipeline remains the authority.

---

## 9. Safety and privacy

- **Writes are explicit.** Tools write only to the paths passed by the caller.
  `force=false` is the default.
- **Model calls are opt-in.** `agent=true` or `agent_prompt` enables the model
  pass. Without a reachable model, conversion continues with a warning.
- **Prompts are data.** `agent_prompt` is plain text, not code.
- **No secret leakage.** API keys come from the environment and are not written
  into PDFs or tool responses. Do not put secrets in `agent_prompt`.
- **Attachments embed code.** Use `attachments=true` only when that is
  appropriate for the distribution channel.
- **External processes use argument lists.** Calibre and Pandoc are not invoked
  through a shell.

---

## 10. Cheat sheet

These are the call arguments you would pass through an MCP client:

```python
# Health
await session.call_tool("list_formats", {})
await session.call_tool("doctor", {})
await session.call_tool("skill_info", {})

# Inspect
await session.call_tool("inspect_book", {"source": "/books/book.epub"})
await session.call_tool(
    "read_chapter", {"source": "/books/book.epub", "chapter": 1}
)

# Convert
await session.call_tool("convert_book", {"source": "/books/book.epub"})
await session.call_tool(
    "convert_book",
    {
        "source": "/books/book.epub",
        "style": "oreilly",
        "page_size": "Letter",
        "toc_depth": 3,
        "force": True,
    },
)
await session.call_tool(
    "convert_book", {"source": "/books/book.epub", "attachments": True}
)
await session.call_tool(
    "convert_book",
    {
        "source": "/books/book.epub",
        "agent": True,
        "agent_prompt": "Feedback: ...",
    },
)

# Batch
await session.call_tool(
    "convert_batch",
    {
        "sources": ["/books/a.epub", "/books/b.mobi"],
        "output_dir": "/books/out",
    },
)

# Quality
await session.call_tool("verify_pdf", {"pdf": "/books/book.pdf"})
await session.call_tool("roundtrip_book", {"source": "/books/book.epub"})
```

Resource:

```text
ebook2pdf://userguide
```

---

## 11. Where to go next

| Document | Contents |
|----------|----------|
| `doc/MCP.md` | Configuration reference and tool summary |
| `doc/DESIGN.md` | Architecture, UML views and design decisions |
| `src/ebook2pdf/USERGUIDE.md` | Complete CLI/GUI/agent guide |
| `doc/ROUNDTRIP.md` | Round-trip methodology |
| `~/.config/opencode/skills/ebook2pdf/SKILL.md` | Repair-agent playbook |

If you are extending the server, keep new tools thin: validate inputs, call the
pipeline, return JSON. Put conversation and planning in the host, not in
ebook2pdf.
