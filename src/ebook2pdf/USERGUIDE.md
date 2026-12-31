# ebook2pdf — complete user guide

ebook2pdf converts ebooks and book-like HTML into clean, paginated,
margin-safe PDFs by default. It can also export EPUB, HTML, ODT, DOCX, Typst and
LaTeX. The PDF pipeline is designed for programming and technical books that
were produced by a PDF extractor or a lossy ebook converter: code split into
one paragraph per visual line, bullets represented by `●`, headings demoted
to paragraphs, and publisher CSS that no longer makes sense.

By default `--style auto` detects the publisher from embedded metadata (with
title, author, filename, stylesheet names and remaining metadata as fallbacks)
and selects Manning, O’Reilly, Packt, BPB, Rheinwerk, Wiley, CRC Press, IOP
Publishing, Leanpub or Zavora. If detection fails, Manning is used. An explicit
`--style` always wins. None of the layouts carries publisher branding.

---

## 1. Install

Requirements:

- Python 3.12 or newer.
- WeasyPrint and its native libraries (Pango, cairo, gdk-pixbuf) on Linux.
- Calibre (`ebook-convert`) for MOBI/AZW3/DOCX/ODT/RTF/TXT/PDF/CBZ inputs.
- Pandoc is optional.
- PySide6 is the optional Qt GUI (`uv sync --extra gui`); the CLI works without GUI dependencies.

From the project checkout:

```bash
cd /home/sysadmin/Projects/00-local/ebook2pdf
mise trust
mise install
uv sync
uv sync --extra gui        # optional PySide6 GUI
uv sync --extra mcp        # optional MCP agent-server tools
uv run ebook2pdf --help
```

From a Debian package:

```bash
sudo dpkg -i ebook2pdf_0.3.0_all.deb
ebook2pdf doctor
```

The package’s runtime dependencies are the Debian packages for WeasyPrint,
PyMuPDF, BeautifulSoup, lxml, EbookLib, Pillow, Markdown, HTTPX, Typer and
Rich. Calibre and Pandoc are recommendations.

---

## 2. Quick start

```bash
# EPUB -> PDF beside the input
ebook2pdf convert book.epub

# Explicit output
ebook2pdf convert book.epub -o book.pdf

# Packt layout
ebook2pdf convert book.epub --style packt

# HTML directory
ebook2pdf convert ./handbook --title "Internal Handbook"

# Markdown with saveable code attachments
ebook2pdf convert notes.md --attachments

# Editable/source formats
ebook2pdf convert book.epub --format odt -o book.odt
ebook2pdf convert book.epub -o book.typ
ebook2pdf convert book.epub --format latex -o book.tex

# Fetch a documentation site to EPUB
ebook2pdf fetch https://docs.example.com/guide/ --format epub

# Inspect without rendering
ebook2pdf inspect book.mobi

# Measure source -> PDF coverage
ebook2pdf roundtrip book.epub --min-text 0.97 --min-code 0.95

# Full help
ebook2pdf -h
ebook2pdf help
ebook2pdf help convert
ebook2pdf userguide
```

`ebook2pdf userguide` uses `$PAGER`/`less` when stdout is a terminal. Use
`ebook2pdf userguide --no-pager` to print the guide directly.

---

## 3. Command reference

### `convert`

```text
ebook2pdf convert SOURCE... [OPTIONS]
```

Ingests one book and rebuilds its structure. It writes PDF by default; use
`--format` or a recognized output suffix to select another final format. The
PDF output is paginated and verified by default. Other formats are exported
without PDF page rendering or margin verification.

Conversion stages print progress with their duration. PDF output runs the HTML,
layout, render, optional attachment and verification stages; non-PDF output
runs the shared ingest steps followed by its format exporter. `-q, --quiet`
suppresses progress lines.

Options:

| Option | Meaning |
|--------|---------|
| `-o, --output PATH` | Destination file. Single input only. A recognized suffix selects the format; otherwise the default is input stem + `.pdf`. |
| `-O, --output-dir PATH` | Directory for batch outputs (or one input's named output). |
| `--fail-fast` | Stop a batch at the first failure. |
| `-q, --quiet` | Suppress per-stage progress lines; results still print. |
| `--format, --output-format FORMAT` | `pdf` (default), `epub`, `html`, `odt`, `docx`, `typst` or `latex`. Also accepts `typ`/`tex`; a recognized `-o` suffix can select the format. |
| `-s, --style auto|manning|oreilly|packt|bpb|rheinwerk|wiley|crc|iop|leanpub|zavora` | Page layout. Default: `auto`. |
| `--page-size A4|Letter|Legal` | Paper size. Default: `A4`. |
| `--toc-depth 1..3` | Contents depth. Default: `2`. |
| `--attachments/--no-attachments` | Embed each code panel and one ZIP. Default: off. |
| `--verify/--no-verify` | Check text/media margins. Default: on. |
| `--strict` | Exit non-zero on a verification issue. |
| `--keep-work` | Keep intermediate HTML and assets. |
| `--work-dir PATH` | Explicit intermediate directory. |
| `-f, --force` | Overwrite an existing output file. |
| `--title TEXT` | Override the book title (single input only). |
| `--author TEXT` | Override the author (single input only). |
| `--cover PATH` | Explicit cover image (single input only). |
| `--llm/--no-llm` | Enable optional model-assisted heading repair. |
| `--agent/--no-agent` | Enable the skill-guided repair agent. |
| `--agent-prompt` | Extra guidance/feedback for the agent; implies `--agent`. |
| `--agent-prompt-file` | Read agent guidance/feedback from a file; implies `--agent`. |
| `-h, --help` | Show command help. |

Examples:

```bash
ebook2pdf convert book.epub
ebook2pdf convert book.mobi -o book.pdf --style oreilly
ebook2pdf convert ./docs --title "Internal Handbook" --toc-depth 3
ebook2pdf convert book.epub --attachments --keep-work
ebook2pdf convert book.epub --llm --strict
ebook2pdf convert a.epub b.mobi c.md -O out/
ebook2pdf convert ./books/*.epub -O out/ --fail-fast
ebook2pdf convert book.epub --format typst -o book.typ
ebook2pdf convert book.epub --format epub -O out/
```

#### Output formats

PDF remains the default. If both `--format` and a recognized output suffix are
given, they must agree. The suffixes `.typ`/`.typst` and `.tex` select Typst
and LaTeX respectively.

| Format | Output behavior |
|--------|-----------------|
| PDF | Paginated output with the selected template, optional code attachments and margin verification. |
| EPUB | EPUB package containing referenced images. |
| HTML | One HTML document with referenced images embedded as data URLs. |
| ODT | Standalone editable ODT document with images embedded. |
| DOCX | Standalone editable DOCX (Word) document with images embedded. |
| Typst | Editable `.typ` source; referenced images and code listings are copied into a sibling `<name>.assets/` directory. |
| LaTeX | Editable `.tex` source; referenced images and code listings are copied into a sibling `<name>.assets/` directory. |

The layout templates, page size, PDF attachments and margin verification are
PDF-rendering features. Typst and LaTeX exports are source files; compile them
with the matching compiler if you need a PDF. Compilers are not needed to
export the source.

### `agent`

```text
ebook2pdf agent SOURCE [OPTIONS]
```

Converts with the optional repair agent. It loads the `ebook2pdf` skill from
`~/.config/opencode/skills/ebook2pdf/SKILL.md` (or
`EBOOK2PDF_SKILL_PATH`) and asks a reachable model for JSON decisions about
ambiguous headings and unknown code labels. It is equivalent to
`ebook2pdf convert --agent`.

### Batch conversion

`convert` and `agent` accept more than one input. They are processed one by
one; each result is reported and the batch continues after a failure unless
`--fail-fast` is used. Use `--output-dir` to collect the selected output files
in one place; otherwise each output is written beside its source. `--output`,
`--title`, `--author`, `--cover` and `--work-dir` remain single-book options.

The exit status is non-zero if any item failed. The GUI exposes the same
workflow with a multi-select input list and **Convert all**.

The agent can also receive feedback from a previous run:

```bash
ebook2pdf agent book.epub --agent-prompt "Treat short lowercase lines as code."
ebook2pdf agent book.epub --agent-prompt-file feedback.txt
```

`--agent-prompt` is sent as authoritative guidance for the ambiguous items. It
never permits rewriting normal prose.

### `inspect`

```text
ebook2pdf inspect SOURCE [--json]
```

Shows format detection, title, author, cover, chapter list and extraction
warnings without rendering. `--json` is suitable for scripts.

### `verify`

```text
ebook2pdf verify PDF [--top-cm N] [--bottom-cm N] [--left-cm N] [--right-cm N]
```

Re-checks a generated PDF. It reports text below the bottom border, text
beyond the right/left border, spans at the page edge, and images, table
borders or other drawings outside the text box. `--no-strict-media` reports
media outside the box without failing.

### `roundtrip`

```text
ebook2pdf roundtrip SOURCE [--min-text 0.95] [--min-code 0.90]
```

Converts, extracts text with PyMuPDF, and compares it with the source book.
It checks source-token coverage and code-block coverage. The command exits
non-zero when either threshold is not met.

### `formats`

Lists supported **input** extensions and whether they use native, Markdown,
HTML or Calibre handling. See [Output formats](#output-formats) for final
conversion formats.

### `fetch`

```text
ebook2pdf fetch URL [OPTIONS]
```

Fetches one web page or crawls a bounded documentation site and writes PDF by
default. `--format`/`-f` selects `pdf`, `epub`, `html`, `odt`, `docx`, `typst` or
`latex`; `-o` selects the destination file. Unlike `convert`, `fetch` uses the
explicit format option (PDF by default) rather than inferring the format from
the output suffix.

```bash
ebook2pdf fetch https://docs.example.com/guide/ --format epub
ebook2pdf fetch https://example.com/article.html -f odt -o article.odt
ebook2pdf fetch https://docs.example.com/ --format typst --max-pages 40 --depth 2
ebook2pdf fetch https://docs.example.com/guide/ --aggressive --max-pages 120
```

The site crawl respects robots.txt and the site's crawl delay by default.
Use `--max-pages`, `--depth` and `--delay` to bound the crawl. `--ignore-robots`
is available for normal fetches where you have permission to disregard
robots.txt. The opt-in `--aggressive` mode uses an available LLM to rank links
and broadens discovery, but remains same-host/path, honors robots.txt, keeps at
least a 0.5-second request delay, and is capped at 200 pages / depth 8. When no
LLM is reachable it continues with deterministic ordering. This is independent
of `--llm`, which is the PDF title-repair option.

### `journal`

The local learning journal only stores entries you explicitly add. Each entry
captures a category, symptom, resolution and reusable lesson. URLs, email
addresses, home usernames and common credential assignments are redacted before
storage. The journal is limited to 100 entries at
`~/.local/var/ebook2pdf/learning.jsonl`; set `EBOOK2PDF_JOURNAL_PATH` to use a
different location.

```bash
ebook2pdf journal add --category layout \
  --symptom "A code block crossed the right margin" \
  --resolution "Wrapped long lines before rendering" \
  --lesson "Check extracted code width before final PDF verification" --verified
ebook2pdf journal list
ebook2pdf journal export --output lessons.md
```

Entries are unverified by default. Only `--verified` lessons appear in the
sanitized Markdown handoff; export does not include raw sources or unresolved
notes. The GUI has a Learning Journal tab for review, entry and export.

### `styles`

Describes every built-in layout.

### `doctor`

Checks Python, WeasyPrint, PyMuPDF, BeautifulSoup, EbookLib, Markdown, Typer,
Calibre, Pandoc, fontconfig, Debian packaging tools and the configured LLM
provider. Missing optional tools are warnings; missing required modules fail.

### `help`

```text
ebook2pdf help
ebook2pdf help convert
ebook2pdf help userguide
```

Shows the main help or the help for one command. `-h` and `--help` work on
both the main command and every subcommand.

### `userguide`

Shows this complete guide. It uses the system pager when available.

### `mcp`

```text
ebook2pdf mcp
```

Serves the ebook2pdf pipeline as MCP tools over stdio for OpenCode, Claude
Desktop or another MCP host. Tools include `inspect_book`, `read_chapter`, `convert_book`,
`convert_batch`, `verify_pdf`, `roundtrip_book`, `doctor` and `skill_info`;
the complete user guide is available as `ebook2pdf://userguide`.

Install the optional server:

```bash
uv sync --extra mcp
```

OpenCode configuration:

```json
{"mcpServers":{"ebook2pdf":{"type":"local","command":["ebook2pdf","mcp"],"enabled":true}}}
```

See `doc/MCP.md` for the configuration reference and
`doc/MCP-TUTORIAL.md` for a detailed tutorial with examples.

### `gui`

Launches the optional Qt GUI; install it with `uv sync --extra gui`. The
single-document window has Convert, Fetch and Learning Journal tabs, File/Run/
Tools/View menus, a toolbar and a dockable Activity panel. A dark theme is the
default. The conversion tab supports multiple files/folders, output directory, layout, attachments,
verification, optional LLM/agent passes and agent guidance. Fetch exposes a
bounded, polite web workflow; aggressive LLM-assisted crawling remains CLI-only.
The journal tab reviews local sanitized entries and exports verified lessons.
The CLI and GUI share the same conversion/fetch services.

The package also installs `qEbook2pdf`, a shortcut for `ebook2pdf gui`.
The shortcut launches the same Qt window as `ebook2pdf gui`.

### `version`

Prints the package version, Python version and platform.

---

## 4. Supported inputs

| Input | Handling |
|-------|----------|
| `.epub` | Native EPUB reader. |
| PDF-derived EPUB | Repair pass reconstructs chapters/code/bullets. |
| `.html`, `.htm`, `.xhtml` | Native HTML reader with chapter splitting. |
| Directory | Reads HTML pages recursively. |
| `http(s)://` | Fetches one HTML page and downloads its images. |
| `.md`, `.markdown` | Python-Markdown with fenced code, tables and lists. |
| `.zip` | Unpacks and looks for an EPUB or HTML entry point. |
| `.txt`, `.docx`, `.odt`, `.rtf`, `.mobi`, `.azw`, `.azw3`, `.fb2`, `.lit`, `.pdb`, `.pdf`, `.cbz` | Normalised to EPUB by Calibre, then read natively. |

PDF input is reflowed through Calibre. This is lossy; the tool warns rather
than pretending the original layout can be recovered.

---

## 5. Chapter and contents detection

Chapter titles are taken from the first real `h1` or `h2`, including headings
nested inside EPUB 3 `<section>`/`<header>` wrappers. Structured publisher
markup such as `chapnum`/`chaptitle` and Manning’s
`chapter-title-numbering`/`chapter-title-text` is understood. Split words and
numeric-only labels are repaired (`C HAPTER 3`, `Move ment`, `7` + title →
`Chapter 3`, `Movement`, `Chapter 7`).

The generated contents page is deliberately selective:

- source title pages, copyright pages, source contents pages and colophons are
  not rendered as chapters;
- entries that are only “Section 1”, “Section 2”, etc. are never synthesized;
- about-the-author/reviewer, acknowledgements, contributors and index pages are
  rendered without appearing in the generated contents;
- chapter, part, appendix and preface entries are included;
- untitled sections are rendered without a heading and are excluded from the
  generated contents.

This avoids duplicate contents pages and empty “Section” headings.

## 6. Layouts

### Manning

Sans-serif body, blue accents, chapter label above the title, light code
panels with a blue edge, ruled tables, note blocks and a running footer.
No Manning branding is used. This is the fallback when auto-detection finds
no known publisher.

### O’Reilly

Serif body, green/black accents, left-aligned title page, sans-serif
headings, green-edged code panels and warm note blocks. No O’Reilly branding
is used.

### Packt

Sans-serif body, orange accents, left-aligned title page with an orange top
rule, warm code panels, orange table heads and note blocks. No Packt branding
is used.

### BPB

Sans-serif body, navy/teal accents, centred title page, cool blue code panels
and teal table heads. No BPB branding is used.

### Rheinwerk

Serif body, sans-serif headings, deep blue/orange accents, left-aligned title
page, blue-edged code panels and cool note blocks. No Rheinwerk branding is
used.

### Wiley

Serif body with Source Sans headings, navy/blue accents and pale blue panels.
No Wiley branding is used.

### CRC Press

Serif body, scholarly blue accents and grey code/table panels. No CRC Press
branding is used.

### IOP Publishing

Serif body with Franklin Gothic-style headings, teal accents and cool technical
panels. No IOP branding is used.

### Leanpub

Sans-serif body, orange accents, simple code panels and a clean title page. No
Leanpub branding is used.

### Zavora

Sans-serif body, green accents, dark technical headings and pale green panels.
No Zavora branding is used.

The GUI style selector defaults to **auto** and logs the resolved style for
each book as `style=<name> auto`. All GUI controls have hover tooltips. The CLI prints
`style: <name> (auto-detected)` and an `override: --style ...` line, so a book
can be retried with another template. All layouts use:

- justified prose with hyphenation;
- a small body inset so justified glyphs cannot cross the border;
- whole-code-panel page breaks;
- fixed-layout tables with wrapping cells;
- linked contents with real page numbers;
- PDF bookmarks for chapters and sections;
- images and tables constrained to the text width.

---

## 7. What happens to a PDF-derived EPUB

The repair pass recognises:

- zero `<pre>` elements but hundreds of `class_s9*` paragraphs;
- bullet runs written as `●` paragraphs;
- `h1` “Chapter N” followed by an `h2` title;
- more than one `h1` in a spine document;
- real sections demoted to `h5`/`h6`.

It then:

1. splits spine documents at every `h1`;
2. consumes the following `h2` as the chapter title;
3. maps indentation classes to four-space code levels;
4. groups code runs into code panels with a language label;
5. rebuilds bullet lists, notes, tables and images;
6. promotes `h5`/`h6` back to sections;
7. repairs NBSPs, spaces before punctuation, missing spaces after commas and
   `vs..NET`-style artefacts;
8. preserves genuine source truncations rather than inventing code.

If a source code block is missing a brace or a line, ebook2pdf does not guess.
Use the source or the original publisher to fill that gap.

---

### Equations

Publisher equations are normalised into a three-cell layout: an invisible
spacer, a centred equation image/MathML block, and a right-aligned equation
number. This applies to `figure.BS_math`, to figures that contain only an image
and a parenthesised number, and to equations nested inside list items. The
vertical spacing stays close to the surrounding prose, and figcaptions are not
centred.

The verifier finds standalone equation labels such as `(0.1)` in the rendered
PDF. When an associated image is present, it checks that the image is centred
on the page and that the label's right edge is on the text margin. A failure is
reported as an equation alignment issue and makes `--strict` fail.

Block MathML is converted to wrappable centred text because WeasyPrint does not
lay out every MathML table. Long formulas therefore wrap inside the text box
instead of extending past the right margin.

### Code recovery

Two common EPUB defects are repaired before rendering:

- code split into one paragraph per visual code line is rejoined into a single
  code block;
- flattened C/C++ snippets that start with `#include`/`#define` are split back
  into readable lines and indented from braces.

Non-breaking spaces are normalised to ordinary spaces in prose and code lines.
Dense index navigation rows can wrap instead of forming one unbreakable line.
If an EPUB manifest lists files that are absent from the archive, ebook2pdf
reads a sanitized copy and records a warning instead of aborting.

## 8. Code attachments

`--attachments` embeds each code panel as a real file and adds one
`code_examples.zip` containing every listing and a README index.

- Acrobat/Foxit: click the paperclip at the top-right of a code panel.
- Okular: right-click the paperclip and choose **Save ‘listing-…’**, or use
  **File → Embedded Files** for the ZIP.
- Chrome’s built-in PDF viewer may not expose attachments; code remains
  selectable and copyable.

A PDF has no portable JavaScript save button, so attachments are the reliable
mechanism.

---

## 9. Agentic repair and the optional model pass

Two levels of model assistance are available.

### `--llm`

A conservative title/heading cleanup. No configuration is required: with
`--llm`, ebook2pdf probes local OpenAI/Anthropic-compatible servers —
Basalt `http://127.0.0.1:18080` (highest priority), Strata
`http://127.0.0.1:8090` and Ollama `http://127.0.0.1:11434` — and uses the
model they serve. Embedding-only models are ignored.

The environment variables are optional overrides (usable in the project
`.env` too):

```bash
export EBOOK2PDF_API_URL=https://api.openai.com/v1  # replaces the probe list
export EBOOK2PDF_API_MODEL=gpt-4.1-mini             # pins the model
export EBOOK2PDF_API_KEY=sk-...                     # Bearer token for remotes
```

### `--agent` / `ebook2pdf agent`

The repair agent loads the `ebook2pdf` skill guide and inspects a compact list
of ambiguous items: suspicious headings, code blocks with unknown language
labels, and paragraphs that strongly look like code. It returns JSON decisions
(`set_text`, `set_language`, `make_code`, `keep`) which the pipeline applies.
It never rewrites body prose and cannot change margins or layout.

A second, post-render layout review runs only when verification finds media
outside the text box or misaligned equations. It can choose `fit_media` (scale
and centre figures, images and SVG) or `align_equations` (centre display
equations and right-align their numbers), apply a deterministic stylesheet,
then re-render once. It cannot rewrite prose, CSS or page geometry. This is
why a hint such as "figures extend beyond the right margin" now produces a
layout repair instead of being ignored by the structural agent.

The agent looks for the skill in this order:

1. `EBOOK2PDF_SKILL_PATH`
2. `~/.config/opencode/skills/ebook2pdf/SKILL.md`
3. `~/dotfiles/skills/ebook2pdf/SKILL.md`
4. packaged `AGENT_GUIDE.md` fallback

Set `EBOOK2PDF_SKILL_PATH` to a file or directory to override it.

If the API variables are not set, ebook2pdf probes
`http://127.0.0.1:11434/api/tags` (override with `EBOOK2PDF_OLLAMA_URL`) and
uses the first non-embedding local model. A malformed answer or unreachable
model is a warning, not a failure. `ebook2pdf doctor` shows the skill path,
provider, model and endpoint.

Use `--agent-prompt` or `--agent-prompt-file` to add feedback from a previous
run. The text is sent with the ambiguous items and is authoritative for those
decisions. The GUI exposes the same field as **Agent guidance / feedback**,
with a **Load feedback file…** button.

---

## 10. MCP / agent-shell mode

For a full agent shell, use the optional MCP server rather than embedding a
second agent loop:

```bash
uv sync --extra mcp
ebook2pdf mcp
```

Add it to OpenCode as a local MCP server, then ask the host to inspect,
convert, verify or round-trip books. The host owns the conversation and tool
loop; ebook2pdf supplies deterministic pipeline tools. `inspect_book`,
`convert_book`, `convert_batch`, `verify_pdf` and `roundtrip_book` are all
available. See `doc/MCP.md` for the configuration reference and
`doc/MCP-TUTORIAL.md` for a step-by-step tutorial with examples.

## 11. Verification

Every `convert` run verifies the generated PDF by default. The report includes:

- body text below the bottom border;
- text beyond the right border;
- text left of the left border;
- spans at/over the page edge;
- images and drawings outside the text box;
- separate counts for image overflow and drawing overflow;
- the pages affected by media overflow;
- equation labels checked;
- equation-image centring and equation-number right justification;
- justified-text overhang up to 3 pt is tolerated; real overflow still fails;
- extracted text characters and image count;
- contents pages found.

Figures and images are constrained to the text box and centred by default,
including figures that come from the publisher. `RESULT: OK` means all checks
passed. Use `--strict` to make `convert` exit non-zero on a failure.

Margins default to 2.35 cm top/bottom and 2.0 cm left/right for Manning,
Packt and BPB, and 2.4 cm / 2.1 cm for O’Reilly and Rheinwerk. `verify`
accepts explicit margins.

---

## 12. Round-trip testing

`ebook2pdf roundtrip` measures source-to-PDF fidelity:

- token coverage over source text (default threshold 95%);
- code-block coverage (default threshold 90%);
- missing tokens and missing listing filenames.

The test suite uses synthetic normal EPUB, PDF-derived EPUB, Markdown and HTML
directory fixtures. It does not require network access.

---

## 13. Work directories

By default, intermediate HTML and assets are written to a temporary directory
and deleted afterwards. Use `--keep-work` or `--work-dir` to inspect them. The
intermediate `book.html` is useful when a source page looks wrong: open it in a
browser or inspect the generated CSS.

---

## 14. Troubleshooting

**`ebook-convert` not found**

Install Calibre, or convert the input to EPUB/HTML/Markdown first.

**WeasyPrint fails to import or render**

Install the native libraries (`libpango`, `libcairo`, `libgdk-pixbuf`) or the
distribution `weasyprint` package; then run `ebook2pdf doctor`.

**No cover image**

Some EPUBs carry only an SVG-wrapped cover or no cover at all. ebook2pdf uses
the cover image when it can find it; otherwise the title page is the first
page.

**Output exists**

Use `--force` to overwrite.

**Code block looks like a paragraph**

The source may not mark it as code at all. `inspect` and the intermediate
`book.html` show what was extracted. Add an issue with the source snippet if
the deterministic repair missed a pattern.

**LLM/agent says no model**

Run `ebook2pdf doctor`. ebook2pdf probes Basalt (`:18080`), Strata (`:8090`)
and Ollama (`:11434`) by default — start one of them with a chat model, or
set the `EBOOK2PDF_API_*` override variables. Embedding-only models are
ignored.

**Agent uses the fallback guide**

`ebook2pdf doctor` prints the skill path it found. If it reports the packaged
fallback, set `EBOOK2PDF_SKILL_PATH` or restore
`~/.config/opencode/skills/ebook2pdf/SKILL.md`.

**Okular shows a Note instead of saving**

Use right-click → **Save ‘listing-…’**. Okular’s TextSelect mode reserves
double-click for the note window; the note contains the saving instructions.

---

## 15. Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success. |
| 1 | Conversion, rendering or verification failure, or a required dependency is missing. |
| 2 | Invalid command/option or unknown help topic. |

---

## 16. Environment variables

| Variable | Purpose |
|----------|---------|
| `EBOOK2PDF_API_KEY` | Optional Bearer token for remote endpoints. |
| `EBOOK2PDF_API_URL` | Optional override: replaces the local server probe list. |
| `EBOOK2PDF_API_MODEL` | Optional: pins the model instead of auto-detection. |
| `EBOOK2PDF_SKILL_PATH` | Override the `ebook2pdf` skill file/directory. |
| `EBOOK2PDF_OLLAMA_URL` | Ollama base URL; default `http://127.0.0.1:11434`. |
| `PAGER` | Pager used by `ebook2pdf userguide`. |

The project’s `mise.toml` loads `.env` automatically when using
`mise run …` or `mise exec -- …`.

---

## 17. Debian packaging

```bash
mise run deb
# or
dpkg-buildpackage -us -uc -b
```

The binary package installs the console script, modules, styles, man page and
documentation. A source package can be built with `dpkg-buildpackage -S`.

---

## 18. Limits

- Source truncations cannot be reconstructed.
- PDF→EPUB through Calibre is convenience, not fidelity.
- WeasyPrint has no JavaScript; attachments are the portable save mechanism.
- The optional GUI is Qt-only; the CLI remains usable without GUI dependencies.
- Publisher-specific CSS is intentionally discarded in favour of a consistent
  book layout.

---

## 19. License

MIT. See `LICENSE` and `debian/copyright`.
