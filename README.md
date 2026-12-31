# ebook2pdf

Convert poorly formatted ebooks into clean, well-laid-out, margin-safe PDFs.

`ebook2pdf` targets programming and technical books: the kind of EPUB/MOBI/DOCX
that a PDF extractor or Calibre has reduced to one paragraph per visual line,
with code indentation hidden in CSS classes and bullets represented by `●`
characters. It rebuilds the structure deterministically, then paginates with
WeasyPrint.

- **Inputs:** EPUB, PDF-derived EPUB, HTML/XHTML, Markdown, directories, ZIPs,
  URLs, and the formats Calibre can read (MOBI, AZW3, FB2, LIT, PDB, DOCX, ODT,
  RTF, TXT, PDF, CBZ, …).
- **Layouts:** Manning “in Action” inspired (fallback default), O’Reilly
  Programming, Packt, BPB, Rheinwerk, Wiley, CRC Press, IOP Publishing, Leanpub
  and Zavora inspired. All are unbranded.
- **Output:** PDF by default, with A4/Letter/Legal page layouts, a cover,
  linked contents, running footers, code panels, tables and notes. You can
  also export EPUB, single-file HTML, ODT, DOCX, editable Typst (`.typ`) or
  editable LaTeX (`.tex`). PDF-only layout verification and attachments are not applied
  to source/document exports.
- **Figures:** publisher figures and images are capped to the text width,
  keep their aspect ratio and are centred; oversized media is reported by page.
- **Equations:** display equations are centred and their numbers are justified
  to the right margin, including equations inside bullet lists. Long MathML is
  rendered as wrappable centred text so it cannot run off the page.
- **Code recovery:** code split into one paragraph per line is rejoined into a
  code block; flattened C/C++ snippets are rebuilt from preprocessor markers.
- **Robust EPUBs:** manifest entries whose files are missing are skipped from a
  sanitized working copy instead of aborting ingestion.
- **Long lines:** non-breaking spaces in navigation rows, code lines and prose
  are normalised so lines can wrap inside the text box.
- **Safety:** after rendering, text, images, table borders and code panels are
  checked against the page margins.
- **Optional:** embed every code block as a saveable attachment plus one ZIP;
  use an OpenAI-compatible model or local Ollama to repair suspicious headings.
- **Testing:** round-trip coverage checks compare source text/code with the text
  extracted from the generated PDF.

## Requirements

- Python 3.12+ (the project uses `mise` + `uv`).
- WeasyPrint’s native libraries (Pango, cairo, gdk-pixbuf) on Linux.
  On Debian/Ubuntu: `sudo apt install weasyprint` or the packages listed in
  `debian/control`.
- **Calibre** (`ebook-convert`) for MOBI/AZW3/DOCX/ODT/RTF/TXT/PDF inputs.
- **Pandoc** is optional; the built-in Markdown and Calibre paths do not need it.
- PySide6 is the optional Qt GUI (`uv sync --extra gui`). The CLI does not require a GUI toolkit.
- The optional MCP server needs `uv sync --extra mcp`; it is only required for agent-host integration.

## Install and run

```bash
cd /home/sysadmin/Projects/00-local/ebook2pdf
mise trust
mise install
uv sync

# Optional Qt desktop GUI
uv sync --extra gui

# Run from the checkout
uv run ebook2pdf --help
uv run ebook2pdf convert book.epub
uv run ebook2pdf gui

# The installed shortcut is equivalent to the last command
qEbook2pdf
```

After a Debian package is built and installed, the `ebook2pdf` command is on
`PATH`.

## Quick start

```bash
# EPUB -> PDF in the same directory
ebook2pdf convert book.epub

# Explicit output and Packt layout
ebook2pdf convert book.epub -o book.pdf --style packt

# A folder of HTML chapters, with a custom title
ebook2pdf convert ./handbook --title "Internal Handbook" --toc-depth 3

# Markdown with saveable code attachments
ebook2pdf convert notes.md --attachments

# Editable/source outputs (also inferred from a recognized -o suffix)
ebook2pdf convert book.epub --format odt -o book.odt
ebook2pdf convert book.epub -o book.typ
ebook2pdf convert book.epub --format latex -o book.tex

# Fetch a documentation site to EPUB
ebook2pdf fetch https://docs.example.com/guide/ --format epub

# Optional bounded, LLM-assisted link ranking (still respects robots.txt)
ebook2pdf fetch https://docs.example.com/guide/ --aggressive --max-pages 120

# Record and export a reviewed lesson for a future iteration
ebook2pdf journal add --category fetch --symptom "A docs crawl missed chapters" \
  --resolution "Used the site's rendered table of contents" \
  --lesson "Prefer declared chapter order when it is available" --verified
ebook2pdf journal list
ebook2pdf journal export --output lessons.md

# Inspect without rendering
ebook2pdf inspect book.mobi

# Agentic repair (loads the ebook2pdf skill)
ebook2pdf agent book.epub

# Same, with feedback from a previous run
ebook2pdf agent book.epub --agent-prompt "Treat short lowercase lines as code."
ebook2pdf agent book.epub --agent-prompt-file feedback.txt

# Help and the complete guide
ebook2pdf -h
ebook2pdf help convert
ebook2pdf userguide

# Convert and measure source -> PDF coverage
ebook2pdf roundtrip book.epub --min-text 0.97 --min-code 0.95

# Environment check
ebook2pdf doctor
```

## Commands

Run `ebook2pdf <command> --help` for the full help text and examples.

| Command | Purpose |
|---------|---------|
| `convert` | Ingest, rebuild, paginate and verify one or many books. |
| `inspect` | Show format, metadata, chapters and extraction warnings without rendering. |
| `verify` | Re-check a generated PDF against explicit margins. |
| `roundtrip` | Convert, then compare source text/code with the PDF-extracted text. |
| `fetch` | Fetch a web page or documentation site to any supported output format. |
| `formats` | List supported extensions and their handling path. |
| `styles` | Describe every built-in layout. |
| `agent` | Convert with the optional repair agent; loads the `ebook2pdf` skill from `~/.config/opencode/skills/ebook2pdf/`. |
| `mcp` | Serve the pipeline as MCP tools for OpenCode/Claude/etc. |
| `doctor` | Check Python, libraries, Calibre, Pandoc, packaging tools and LLM/agent reachability. |
| `help` | Show the main help or one command's help (`ebook2pdf help convert`). |
| `userguide` | Show the complete guide through `$PAGER` (`--no-pager` prints it). |
| `gui` | Launch the optional PySide6 Qt desktop GUI. |
| `journal` | Record, review and export sanitized local lessons. |
| `qEbook2pdf` | Installed launcher for the Qt desktop GUI. |
| `version` | Print version and platform details. |

### `convert` options

| Option | Meaning |
|--------|---------|
| `-o, --output` | Destination file for one input. Its suffix selects the format when recognized; otherwise PDF is the default. |
| `-O, --output-dir` | Directory for batch outputs, or one input's named output. |
| `--fail-fast` | Stop a batch at the first failure. |
| `-s, --style` | `auto` (default) or any template: `manning`, `oreilly`, `packt`, `bpb`, `rheinwerk`, `wiley`, `crc`, `iop`, `leanpub`, `zavora`. |
| `--format, --output-format` | `pdf` (default), `epub`, `html`, `odt`, `docx`, `typst`, or `latex`; can be inferred from `-o`. |
| `--page-size` | `A4` (default), `Letter`, `Legal`. |
| `--toc-depth` | 1–3; level 2 is the default. |
| `--attachments` | Embed each code panel as a file plus `code_examples.zip`. |
| `--verify/--no-verify` | Run margin verification (on by default). |
| `--strict` | Exit non-zero if verification finds a layout problem. |
| `--keep-work` | Keep the intermediate `book.html` and assets. |
| `--work-dir` | Use a specific intermediate directory. |
| `-f, --force` | Overwrite an existing output file. |
| `--title`, `--author`, `--cover` | Override metadata/cover (single input only). |
| `--llm/--no-llm` | Enable optional model-assisted heading repair. |
| `--agent/--no-agent` | Enable the repair agent; loads the `ebook2pdf` skill guide. |
| `--agent-prompt` | Extra guidance/feedback for the agent; implies `--agent`. |
| `--agent-prompt-file` | Read agent guidance/feedback from a file; implies `--agent`. |
| `--llm-api-url` | LLM API endpoint URL; replaces the probe list entirely (env: `EBOOK2PDF_API_URL`). |
| `--llm-api-key` | Bearer token for remote endpoints (env: `EBOOK2PDF_API_KEY`). |
| `--llm-model` | Pin a model name instead of auto-detecting (env: `EBOOK2PDF_API_MODEL`). |
| `--ollama-url` | Ollama base URL; moves the Ollama probe candidate (env: `EBOOK2PDF_OLLAMA_URL`). |

## Supported formats

| Input | Path |
|-------|------|
| `.epub` | Native EPUB reader. Normal EPUBs keep their XHTML; PDF-derived EPUBs go through the repair pass. |
| `.html`, `.htm`, `.xhtml` | Native reader, with chapter splitting at top-level headings. |
| Directory | Recursively reads HTML pages; useful for documentation sites. |
| `http(s)://` | Single-page HTML fetch with remote images downloaded. |
| `.md`, `.markdown` | Python-Markdown with fenced code, tables and lists. |
| `.zip` | Unpacks and looks for an EPUB or HTML entry point. |
| Calibre formats | Normalised to EPUB with `ebook-convert`, then the EPUB reader. |

A PDF input is **reflowed** through Calibre; this is lossy. `ebook2pdf` warns
about it. It never pretends a PDF can be recovered perfectly.

## Batch mode

Pass more than one input and a destination directory:

```bash
ebook2pdf convert first.epub second.mobi third.md -O converted/
```

Books are converted sequentially. A failure is recorded and the remaining
books continue unless `--fail-fast` is used. Without `--output-dir`, each
selected output is written beside its source. `--output`, `--title`, `--author`, `--cover` and
`--work-dir` are single-book options.

## Output formats

PDF remains the default. Use `--format` or a recognized output suffix to select
another format; if both are supplied, they must agree. `typ` and `tex` are
accepted aliases for `typst` and `latex`.

| Format | Artifact and assets |
|--------|---------------------|
| PDF | Paginated output with the selected layout, optional attachments and margin verification. |
| EPUB | EPUB package with its referenced images. |
| HTML | One HTML file with images embedded as data URLs. |
| ODT | Standalone editable ODT document with images embedded; margins and title alignment follow the resolved style. |
| DOCX | Standalone editable DOCX (Word) document with images embedded; margins and title alignment follow the resolved style. |
| Typst | Editable `.typ` source; margins and title alignment follow the resolved style; referenced images and code listings go in a sibling `<name>.assets/` directory. |
| LaTeX | Editable `.tex` source; margins and title alignment follow the resolved style; referenced images and code listings go in a sibling `<name>.assets/` directory. |

The resolved style projects page margins and title alignment into every
editable format (ODT, DOCX, Typst and LaTeX). PDF attachments, margin
verification and the page-size setting remain PDF-rendering features. Typst
and LaTeX are source files; compile them with their respective tools if you
need a PDF. Those compilers are not needed to export the source.

## Fetch web pages and documentation sites

`fetch` turns a page or a bounded crawl of a documentation site into any of the
same output formats. It follows robots.txt by default and observes the site's
crawl delay.

```bash
ebook2pdf fetch https://docs.example.com/guide/ --format epub
ebook2pdf fetch https://example.com/article.html --format odt -o article.odt
ebook2pdf fetch https://docs.example.com/ --format typst --max-pages 40
```

Use `--max-pages`, `--depth` and `--delay` to bound the crawl. `--ignore-robots`
is available for normal fetches where you have permission to disregard
robots.txt. The opt-in `--aggressive` crawl stays on the starting host and path,
honors robots.txt, keeps at least a 0.5-second request delay, and caps discovery
at 200 pages / depth 8. If no LLM is reachable, it falls back to deterministic
link ordering. This is separate from `--llm`, which repairs suspicious PDF
titles.

The Qt GUI is a single-document window with **Convert**, **Fetch** and
**Learning Journal** tabs, File/Run/Tools/View/Help menus, a toolbar and a
dockable Activity panel. The GUI uses a dark theme by default. Fetch is always
polite and bounded; the aggressive LLM crawl option is CLI-only. Journal
entries are added intentionally, stored under `~/.local/var/ebook2pdf/`,
sanitized before saving and limited to the newest 100. Only lessons marked
verified are included in Markdown exports. Install the GUI with
`uv sync --extra gui`.

## Styles

By default `--style auto` inspects embedded publisher metadata, then the title,
author, source filename and remaining metadata. A recognised publisher selects
one of the built-in templates; if nothing is recognised, Manning is used. An
explicit `--style` always wins. The CLI prints the resolved style as
`style: <name> (auto-detected)` and shows the `--style` override command; the
GUI logs `style=<name> auto` for each book. A resolved style projects page
margins and title alignment into ODT, DOCX, Typst and LaTeX exports; in PDF
output the full template applies (colours, code panels, tables, footers).

### Manning (default fallback)

Sans-serif body, blue accents, a chapter label above each title, light code
panels with a blue edge, ruled tables and a footnote-style footer. It is
inspired by Manning’s “in Action” books but carries **no Manning branding**.

### O’Reilly

Serif body, green/black accents, left-aligned title page, serif prose with
sans-serif headings, green-edged code panels and warm note blocks. It is
inspired by O’Reilly Programming books but carries **no O’Reilly branding**.

### Packt

Sans-serif body, orange accents, a left-aligned title page with an orange top
rule, warm code panels, orange table heads and note blocks. It is inspired by
Packt books but carries **no Packt branding**.

### BPB

Sans-serif body, navy/teal accents, a centred title page, cool blue code
panels, teal table heads and note blocks. It is inspired by BPB Publications
books but carries **no BPB branding**.

### Rheinwerk

Serif body with sans-serif headings, deep blue and orange accents, a
left-aligned title page, blue-edged code panels and cool note blocks. It is
inspired by Rheinwerk Computing books but carries **no Rheinwerk branding**.

### Wiley

Serif body with Source Sans headings, navy/blue accents, pale blue note and
code panels. It is inspired by Wiley technical books but carries **no Wiley
branding**.

### CRC Press

Serif body, scholarly blue accents, grey code and table panels. It is inspired
by CRC Press books but carries **no CRC Press branding**.

### IOP Publishing

Serif body with Franklin Gothic-style headings, teal accents and cool technical
panels. It is inspired by IOP Publishing books but carries **no IOP branding**.

### Leanpub

Sans-serif body, orange accents, simple code panels and a clean title page. It
is inspired by Leanpub books but carries **no Leanpub branding**.

### Zavora

Sans-serif body, green accents, dark technical headings and pale green panels.
It is inspired by Zavora Technologies books but carries **no Zavora branding**.

## Code reconstruction

The repair pass is the heart of the project. It recognises PDF-derived EPUBs by:

- no `<pre>` elements but hundreds of `class_s9*` paragraphs;
- bullet runs represented by `●`/`•` paragraphs;
- `h1` “Chapter N” followed by an `h2` title;
- multiple `h1` elements in one spine document;
- real sections demoted to `h5`/`h6`.

It then:

1. splits spine documents at every `h1` (and consumes the following `h2` as the
   chapter title);
2. maps the converter’s CSS indentation classes to 4-space code indentation;
3. groups code runs into `<pre>` panels with a language label;
4. rebuilds bullets, notes, tables and images;
5. promotes `h5`/`h6` back to sections;
6. cleans NBSPs, spaces before punctuation, missing spaces after commas and
   broken `vs..NET`-style text;
7. leaves genuine source truncations alone rather than inventing code.

See `doc/DESIGN.md` for the full decision log.

## MCP / agent-shell integration (optional)

`ebook2pdf mcp` exposes the pipeline as MCP tools over stdio, so OpenCode or
another MCP host can drive inspect → convert → verify → roundtrip in a normal
agent shell. It is the recommended way to offload the whole flow to an LLM
while keeping the deterministic pipeline as the execution layer.

```bash
uv sync --extra mcp
ebook2pdf mcp
```

Add it to OpenCode as a local MCP server:

```bash
opencode mcp add ebook2pdf -- ebook2pdf mcp
# or add it to opencode.json:
# {"mcp":{"servers":{"ebook2pdf":{"type":"local","command":["ebook2pdf","mcp"]}}}}
```

Tools: `list_formats`, `doctor`, `skill_info`, `inspect_book`,
`read_chapter`, `convert_book`, `convert_batch`, `verify_pdf`,
`roundtrip_book`; resource `ebook2pdf://userguide`. See `doc/MCP.md` for the
configuration reference and `doc/MCP-TUTORIAL.md` for a hands-on tutorial.

## Agentic repair (optional)

`ebook2pdf agent` (or `convert --agent`) loads the `ebook2pdf` skill from
`~/.config/opencode/skills/ebook2pdf/SKILL.md` and gives an available model a
narrow job: classify ambiguous headings and unknown code labels and return
JSON decisions. The deterministic pipeline still does all parsing and layout;
the agent cannot rewrite body prose or change margins.

After rendering, a second, narrower agent pass can react to margin
verification. If images or drawings cross the text box, it may choose
`fit_media` (scale and centre figures) or `align_equations` (centre equations
and right-align their numbers), and re-renders once. A clean conversion makes
no extra model call. Layout
feedback such as "figures extend beyond the right margin" is handled by this
pass instead of the structural heading/code pass.

If the skill file is absent, the packaged `AGENT_GUIDE.md` fallback is used.
Set `EBOOK2PDF_SKILL_PATH` to override the path. The agent requires a
reachable OpenAI-compatible endpoint or Ollama chat model; otherwise it is
skipped with a warning.

Pass additional guidance with `--agent-prompt` (or `--agent-prompt-file`).
This is useful for feedback from a previous run, e.g. "treat short lowercase
lines in this book as code" or "use British spelling in headings". The text is
sent with the ambiguous items and is authoritative for those decisions. The
GUI has the same field under **Agent guidance / feedback**, with a
**Load feedback file…** button.

## LLM support (optional)

The deterministic pipeline is the default and needs no network. With `--llm` or
`--agent`, ebook2pdf probes local OpenAI/Anthropic-compatible servers in this
order:

1. Basalt `http://127.0.0.1:18080` (this host's setup; model `qwen4-stp-2`)
2. Basalt `http://127.0.0.1:8080` (default port; model auto-detected)
3. Ollama `http://127.0.0.1:11434` (model auto-detected)
4. Strata `http://127.0.0.1:8090` (model auto-detected)

Embedding-only models are ignored. The first reachable server wins. No
configuration is required.

### Configuration

There are three sources, applied in order of precedence (**CLI > env > TOML > defaults**):

#### 1. TOML config file

ebook2pdf looks for `./ebook2pdf.toml`, then
`~/.config/ebook2pdf/ebook2pdf.toml`, then `~/.ebook2pdf.toml`:

```toml
[llm]
# Optional global overrides. Any empty field falls back to probing.
api_url = ""          # e.g. "https://api.openai.com/v1" to skip probing
api_key = ""          # Bearer token for remote endpoints
model = ""            # e.g. "gpt-4.1-mini" to pin instead of auto-detect
ollama_url = "http://127.0.0.1:11434"
timeout = 60.0        # seconds per probe / chat request

# Custom server list; overrides the default probe list when present.
# Servers are probed in the order listed.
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

#### 2. Environment variables

```bash
export EBOOK2PDF_API_URL=http://127.0.0.1:18080/v1  # replaces probe list
export EBOOK2PDF_API_MODEL=qwen4-stp-2              # pins the model
export EBOOK2PDF_API_KEY=sk-...                     # Bearer token
export EBOOK2PDF_OLLAMA_URL=http://127.0.0.1:11434  # moves Ollama candidate
```

#### 3. CLI options (on `convert` and `fetch`)

```bash
ebook2pdf convert book.epub --llm --llm-api-url https://api.openai.com/v1 \
    --llm-api-key sk-... --llm-model gpt-4.1-mini
ebook2pdf fetch https://docs.example.com/ --llm --ollama-url http://localhost:11434
```

Every prompt is capped (40 headings, 200 characters each, ~8K-token budget) so
models with small context windows are never overwhelmed. The model pass only
repairs **suspicious chapter titles/headings** and returns a warning if it is
unreachable or returns malformed JSON. It never rewrites body prose.

`ebook2pdf doctor` shows which server, provider and model was found.

## Code attachments

With `--attachments`, every code panel gets a paperclip/Save annotation and the
PDF gets a **SAVE ALL CODE EXAMPLES (ZIP)** button on the title page. The ZIP
also appears in the viewer’s embedded-files panel.

- Acrobat/Foxit: click the paperclip.
- Okular: right-click → **Save ‘listing-…’**, or **File → Embedded Files** for
  the ZIP. Okular’s TextSelect mode reserves double-click for its Note window;
  the note contains saving instructions, not a fake success message.
- Chrome’s built-in viewer may not expose PDF attachments; the code remains
  selectable and copyable.

## Verification and round-trip checks

`convert` runs the verifier automatically. It checks:

- body text below the bottom border;
- text beyond the left/right border;
- text at/over the page edge;
- images, table borders and other drawings outside the text box;
- separate counts for images and drawings, plus the pages affected;
- equation labels, equation-number alignment and equation-image centring;
- justified-text overhang up to 3 pt is tolerated, while real overflow fails.

Figures and images are constrained to the text box and centred by default,
including figures supplied by the publisher. `--strict` turns any remaining
media overflow into a failure.

`roundtrip` compares source text and code blocks with text extracted from the
PDF. Default thresholds are 95% token coverage and 90% code-block coverage. The
command is useful after changing the repair heuristics.

## Development

The project uses `mise` + `uv`:

```bash
mise run install      # uv sync
mise run test         # pytest
mise run test-cov     # coverage
mise run lint         # ruff check
mise run fmt          # ruff format
mise run typecheck    # mypy
mise run doctor       # environment report
mise run roundtrip -- book.epub   # round-trip task
mise run clean
```

## Debian packaging

```bash
mise run deb
# or: dpkg-buildpackage -us -uc -b
```

The package installs the `ebook2pdf` console script, the package modules,
styles and a man page. Runtime dependencies are the Debian packages for
WeasyPrint, PyMuPDF, BeautifulSoup, lxml, EbookLib, Pillow, Markdown, HTTPX,
Typer and Rich. Calibre and Pandoc are `Recommends`.

If building on a machine where `python3` is a mise shim, `debian/rules`
prefers `/usr/bin` so pybuild uses the system interpreter.

## Project layout

```
src/ebook2pdf/
  cli.py            Typer CLI and help
  pipeline.py       ingest -> optional LLM/agent -> render -> verify; batch runner
  model.py          Book/Chapter/CodeBlock model
  ingest/           format detection, EPUB/HTML/Markdown/Calibre readers
  ingest/repair.py  PDF-derived EPUB reconstruction
  render/           HTML/TOC, style CSS, WeasyPrint, attachments
  llm.py            OpenAI-compatible + Ollama client
  agent.py          skill-guided JSON repair pass
  skill.py          locate/load the ebook2pdf skill
  mcp_server.py     MCP tools for OpenCode/agent hosts
  AGENT_GUIDE.md    packaged fallback guide
  verify.py         margin/media checks
  roundtrip.py      source vs PDF coverage
  gui.py            Qt GUI launcher
  qt_gui.py         PySide6 SDI front end, conversion/fetch/journal tabs
  learning.py       sanitized local learning journal and Markdown export
  styles/           ten template stylesheets
tests/              unit, repair, render, round-trip, CLI tests
debian/             Debian source packaging
doc/               design and testing notes
```

## Limitations

- PDF-derived EPUBs are lossy at the source; missing braces, quotes or lines
  cannot be recovered and are left untouched.
- WeasyPrint has no JavaScript. A true one-click save button is not portable,
  which is why attachments are used.
- The optional GUI is Qt-only; the CLI remains usable without GUI dependencies.
- Calibre’s PDF→EPUB conversion is not a layout reconstruction tool. It is a
  convenience path, not a promise of fidelity.

## License

MIT. See `debian/copyright`.
