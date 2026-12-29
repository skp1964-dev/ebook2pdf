# ebook2pdf — Design

## 1. Document control

| Field | Value |
|-------|-------|
| Document title | ebook2pdf Design |
| Document version | 2.0 |
| Application version | 0.3.0 |
| Status | Current |
| Last updated | 2026-12-29 |
| Audience | Maintainers, reviewers, agent/tool integrators |
| Diagram notation | UML, rendered with Mermaid |
| Version source of truth | `pyproject.toml` and `src/ebook2pdf/__init__.py` |

The application version is the single package version reported by
`ebook2pdf version`. This document is versioned separately so design changes
can be reviewed without forcing an application release.

### Revision history

| Doc version | App version | Date | Change |
|-------------|-------------|------|--------|
| 1.0 | 0.1.0 | 2026-12-07 | Initial UML design baseline: batch, PySide6/Tk GUI, agent feedback, MCP server. |
| 1.1 | 0.1.0 | 2026-12-07 | Added the MCP tutorial and linked it from the traceability map. |
| 1.2 | 0.1.0 | 2026-12-07 | Figure fitting/centring, media-overflow diagnostics and post-render layout reflection. |
| 1.3 | 0.1.0 | 2026-12-07 | Equation detection, centred equations, right-aligned numbers and equation verification. |
| 1.4 | 0.1.0 | 2026-12-07 | EPUB recovery, code-run and flattened-code repair, MathML wrapping and validation hardening. |
| 1.5 | 0.1.0 | 2026-12-07 | Added Packt, BPB and Rheinwerk layout templates. |
| 1.6 | 0.1.0 | 2026-12-07 | Publisher/style auto-detection and GUI Auto option. |
| 1.7 | 0.1.0 | 2026-12-07 | Added Wiley, CRC Press, IOP, Leanpub and Zavora templates and detection. |
| 1.8 | 0.1.0 | 2026-12-07 | Prune synthetic sections, source contents pages and front-matter ToC entries. |
| 1.9 | 0.3.0 | 2026-12-29 | Format-aware PDF/EPUB/HTML/RTF/Typst/LaTeX exporters and bounded web fetching. |
| 2.0 | 0.3.0 | 2026-12-29 | Qt-only SDI GUI, bounded LLM-assisted link ranking and local reviewed-learning journal. |

---

## 2. Purpose and scope

ebook2pdf converts poorly formatted ebooks and book-like HTML into clean,
paginated, margin-safe PDFs by default, and can also export EPUB, HTML, RTF,
Typst or LaTeX. It targets programming and technical books that a
PDF extractor or lossy converter has reduced to one paragraph per visual code
line, `●` bullets and demoted headings.

### Goals

1. Ingest EPUB, PDF-derived EPUB, HTML, Markdown and Calibre-supported formats;
   export PDF, EPUB, HTML, RTF, Typst or LaTeX.
2. Prefer deterministic transformations; use models only for narrow,
   reviewable ambiguity.
3. Keep ingestion, repair, rendering and verification independent of the CLI,
   GUI and MCP front ends.
4. Make layout defects measurable: text/media margins and round-trip coverage.
5. Ship as a Python package, a Debian package, a GUI and an agent-tool server.

### Non-goals

- Recovering source code that the original extractor deleted.
- Perfect PDF→EPUB reconstruction or vice versa.
- Replacing Calibre/Pandoc as format converters.
- Allowing an LLM to rewrite arbitrary body prose or control page geometry.

---

## 3. Quality attributes

| Attribute | Design response |
|-----------|-----------------|
| Determinism | The deterministic pipeline is always the execution authority; model passes return only structured, validated decisions. |
| Safety | Outputs are verified against margins; overwrite requires `force`; aggressive fetch is same-host/path, robots-compliant, paced and capped. |
| Modularity | Front ends call shared services; ingestion, repair, render, verify, round-trip and learning journal are separate modules. |
| Extensibility | New input formats enter through `ingest`; new front ends use `convert`/`convert_many`; MCP tools are thin adapters. |
| Testability | Synthetic EPUB/HTML/Markdown fixtures; direct pipeline, CLI, Qt and MCP tests. |
| Observability | Warnings, verification summaries, round-trip coverage and `doctor` checks. |
| Portability | PySide6 is optional and required only for the Qt GUI; the CLI/MCP work without GUI dependencies. |

---

## 4. System context and component view

**UML component diagram (logical).** External tools are shown at the edge; the
deterministic pipeline is the center.

```mermaid
flowchart LR
    User["Reader / operator"]
    Agent["Agent host<br/>OpenCode, Claude, etc."]
    CLI["ebook2pdf CLI"]
    GUI["ebook2pdf Qt GUI<br/>SDI tabs + dockable activity"]
    MCP["MCP server<br/>stdio JSON-RPC"]

    subgraph Core["ebook2pdf core"]
        Pipeline["pipeline<br/>convert / convert_many"]
        Fetch["fetch<br/>web crawl + staged assets"]
        Export["exporters<br/>PDF / EPUB / HTML / RTF / Typst / LaTeX"]
        Ingest["ingest<br/>detect + readers"]
        Repair["ingest.repair<br/>PDF-derived repair"]
        Render["render<br/>HTML + IDs + ToC"]
        Attach["render.attachments<br/>code files + ZIP"]
        Verify["verify<br/>margins/media"]
        RoundTrip["roundtrip<br/>coverage"]
        Model["model<br/>Book / Chapter / CodeBlock"]
        Skill["skill<br/>load ebook2pdf guide"]
        AgentPass["agent<br/>JSON decisions"]
        LLM["llm<br/>OpenAI-compatible + Ollama"]
    end

    subgraph External["External services / tools"]
        Weasy["WeasyPrint"]
        PyMuPDF["PyMuPDF"]
        Calibre["Calibre ebook-convert"]
        Pandoc["Pandoc (optional)"]
        LLMAPI["LLM endpoint / Ollama"]
        FS["Filesystem"]
    end

    User --> CLI
    User --> GUI
    Agent --> MCP
    CLI --> Pipeline
    CLI --> Fetch
    GUI --> Pipeline
    MCP --> Pipeline
    MCP --> Verify
    MCP --> RoundTrip
    Fetch --> Pipeline
    Fetch --> Export
    Pipeline --> Ingest
    Ingest --> Repair
    Pipeline --> AgentPass
    AgentPass --> Skill
    AgentPass --> LLM
    Pipeline --> Render
    Pipeline --> Export
    Render --> Attach
    Pipeline --> Verify
    Pipeline --> RoundTrip
    Ingest --> Model
    Repair --> Model
    Render --> Model
    Render --> Weasy
    Verify --> PyMuPDF
    Ingest --> Calibre
    Ingest --> Pandoc
    LLM --> LLMAPI
    Pipeline --> FS
```

### Runtime layers

| Layer | Modules | Responsibility |
|-------|---------|----------------|
| Front ends | `cli.py`, `gui.py`, `qt_gui.py`, `mcp_server.py` | Parse human/agent intent, present progress, call shared services. |
| Orchestration | `pipeline.py` | Single and batch conversion, workdir lifecycle, optional model pass, result aggregation. |
| Web fetch | `fetch.py` | Fetch one page or crawl a bounded docs site, respecting robots.txt/crawl delay and staging images. |
| Domain | `model.py` | `Book`, `Chapter`, `CodeBlock`, batch/result types. |
| Ingestion | `ingest/` | Format detection, EPUB/HTML/Markdown/Calibre readers, PDF-derived repair. |
| PDF rendering | `render/` | PDF HTML preparation, ToC, CSS, WeasyPrint, attachments and margin verification. |
| Output exporters | `exporters/` | Format selection and EPUB, single-file HTML, RTF, Typst and LaTeX writing; PDF remains the default pipeline. |
| Quality | `verify.py`, `roundtrip.py` | Margin/media checks and source→PDF coverage. |
| Intelligence | `llm.py`, `agent.py`, `skill.py` | Optional model client and skill-guided repair decisions. |
| Learning journal | `learning.py` | Explicitly curated, sanitized local fixes and verified lesson exports. |
| Operations | `diagnostics.py`, `errors.py`, `config.py` | Doctor checks, typed errors, environment/tool discovery. |

---

## 5. Domain model

**UML class diagram.** `Book` is format-neutral; `Chapter` keeps sanitised HTML
so inline formatting is not lost; `CodeBlock` is created during rendering so
attachments and the ZIP index share one source of truth.

```mermaid
classDiagram
    class Book {
        +str title
        +str author
        +str subtitle
        +str language
        +list~Chapter~ chapters
        +Path cover_path
        +str copyright_text
        +str source_format
        +Path source_path
        +Path workdir
        +list~str~ warnings
        +list~CodeBlock~ code_blocks
        +add_warning(str)
        +plain_text() str
        +iter_toc() Iterable
    }

    class Chapter {
        +str title
        +str html
        +str label
        +str source
        +str anchor
        +list~TocEntry~ toc
        +text() str
    }

    class TocEntry {
        +int level
        +str title
        +str anchor
    }

    class CodeBlock {
        +str anchor
        +str language
        +str text
        +str filename
        +str chapter_label
        +str chapter_title
        +bool continued
    }

    class ConvertOptions {
        +Style style
        +PageSize page_size
        +int toc_depth
        +bool attachments
        +bool verify
        +bool strict
        +bool keep_work
        +Path work_dir
        +bool force
        +str title
        +str author
        +Path cover
        +bool llm
        +bool agent
        +str agent_prompt
    }

    class ConversionResult {
        +Path pdf
        +Book book
        +RenderResult render
        +Path workdir
        +float elapsed
        +list~str~ warnings
    }

    class BatchItem {
        +str source
        +Path output
        +bool ok
        +ConversionResult result
        +str error
        +float elapsed
    }

    class BatchResult {
        +list~BatchItem~ items
        +float elapsed
        +successes() list
        +failures() list
        +ok() bool
    }

    class AgentReviewResult {
        +list~str~ changes
        +int skipped
        +int candidates
        +str skill_source
        +bool skill_fallback
        +summary() str
    }

    Book "1" *-- "1..*" Chapter
    Chapter "1" *-- "0..*" TocEntry
    Book "1" *-- "0..*" CodeBlock
    ConversionResult "1" *-- "1" Book
    BatchResult "1" *-- "0..*" BatchItem
    BatchItem "0..1" --> "1" ConversionResult
```

### Key model decisions

- **HTML-bearing chapters.** Publisher EPUB/HTML already contains inline
  emphasis, links and tables. Converting every inline element to a block model
  would lose information; the repair pass emits the same HTML vocabulary as the
  normal readers.
- **Renderer-owned `CodeBlock`s.** Only the renderer knows the final language
  label, order and file name, so attachments use its list rather than a second
  parse.
- **Warnings, not hidden failures.** Source limitations and unavailable optional
  services are accumulated on `Book`/`ConversionResult`.

---

## 6. Ingestion and repair

### Chapter and contents heuristics

EPUB 3 often nests the real heading inside `<section><header><h1>`. The reader
first looks for direct-child `h1`/`h2` headings, then falls back to the first
nested heading. Structured classes such as `chapnum`/`chaptitle` and Manning’s
`chapter-title-numbering`/`chapter-title-text` are read separately, so split
words, letter-spaced labels and numeric-only chapter numbers reconstruct
correctly.

Document roles (`epub:type`/`role`) are captured when present, with filename
fallbacks for EPUBs that omit them. Source title/copyright/contents/colophon
documents are skipped. About/acknowledgements/contributors/index documents may
render as front/back matter but are excluded from the generated contents.
`Chapter.include_in_toc` controls the generated contents page; entries without a
trustworthy title are rendered unheaded and excluded. No synthetic
“Section N” title is created.

PDF-derived repair uses the same title/role filtering on its reconstructed
chapters.


**UML activity diagram.** The decision tree is deliberately ordered: repair
only when the PDF-converter signature is present, otherwise preserve publisher
XHTML with normal chapter splitting.

```mermaid
flowchart TD
    A["Source path / URL / directory"] --> B["detect_source()"]
    B --> C{"EPUB?"}
    C -->|yes| D["read_epub()"]
    C -->|no| E{"HTML?"}
    E -->|yes| F["read_html()"]
    E -->|no| G{"Markdown?"}
    G -->|yes| H["read_markdown()"]
    G -->|no| I{"Calibre extension?"}
    I -->|yes| J["ebook-convert → EPUB"]
    J --> D
    I -->|no| K["UnsupportedFormatError"]
    D --> L{"PDF-derived signature?<br/>no pre + class_s9* + bullets + multiple h1"}
    L -->|yes| M["Repairer: split h1, consume h2 title,<br/>group code, bullets, notes, tables, h5/h6"]
    L -->|no| N["chapters_from_soup():<br/>strip chrome, stage images, split headings"]
    F --> N
    H --> N
    M --> O["Book"]
    N --> O
    O --> P["Optional LLM/agent pass"]
    P --> Q["render_book()"]
```

### 6.1 EPUB

`ebooklib` reads metadata and the spine. Images, including `ITEM_COVER` and
SVG-wrapped covers, are staged under `assets/` and rewritten to relative paths.
`pdf_derived_report()` counts `<pre>`, `class_s9*` paragraphs, `●` bullets and
multiple `h1` elements. If detected, `Repairer` reconstructs chapters; otherwise
`chapters_from_soup()` keeps publisher XHTML and splits at top-level headings.

### 6.2 HTML, Markdown and Calibre

HTML is read from a file, directory or URL. The content container is selected
from `main`, `article`, Sphinx `div.document`, `div.markdown-body`, `#content`,
`div.book` or `body`; chrome is removed and images staged.

Markdown uses Python-Markdown with `extra`, `fenced_code`, `tables`,
`sane_lists` and `toc`. Calibre formats are normalized to EPUB with
`ebook-convert --output-profile=tablet --toc-threshold=0`.

### 6.3 Repair heuristics

The repair pass classifies in this order:

1. language label
2. heading
3. strong code class
4. code-start pattern
5. bullet
6. note
7. table
8. ordinary paragraph

Indentation is mapped by hand, not by `text-indent` alone (`s9X` is top-level
despite its first-line indent; `s9Z-0` is one level). The block minimum is
subtracted before emitting four-space levels. Generic heading promotion requires
title case (or `1.`) and rejects lowercase identifiers, Dockerfile commands,
`module.exports` and `key: value` lines. Long complete sentences in code classes
are rescued as prose.

---

## 7. Conversion sequence

**UML sequence diagram — single conversion.**

```mermaid
sequenceDiagram
    autonumber
    actor U as User / front end
    participant P as pipeline.convert
    participant I as ingest_book
    participant R as render_book
    participant E as exporters.write_export
    participant W as WeasyPrint
    participant A as attachments
    participant V as verify_pdf
    participant FS as Filesystem

    U->>P: convert(source, output, options)
    P->>P: validate source, output, force
    P->>P: create workdir
    P->>I: ingest_book(source, workdir, metadata)
    I-->>P: Book(chapters, cover, warnings)
    opt agent/LLM requested and reachable
        P->>P: repair ambiguous headings/labels
    end
    alt PDF output (default)
        P->>R: render_book(book, target, render options)
        R->>W: HTML/CSS → PDF
        W-->>R: PDF
        opt attachments
            R->>A: add code files + ZIP
            A-->>R: annotated PDF
        end
        R->>V: verify margins/media
        V-->>R: VerifyResult
        R-->>P: RenderResult
    else EPUB / HTML / RTF / Typst / LaTeX
        P->>E: write_export(book, target, format)
        E-->>P: output artifact
    end
    P->>FS: keep or remove workdir
    P-->>U: ConversionResult
```

### Figure and media layout

Publisher EPUBs often ship `<figure><img .../></figure>` without a
`figure.figure` class. The stylesheet therefore applies element-level rules,
not class-only rules:

- `figure` resets the user-agent `40px` side margins, centres its contents and
  avoids page breaks inside the figure.
- `figure img`, `figure svg`, `img` and `svg` are capped at `max-width: 100%`
  and `max-height: 22cm`, with `width: auto`/`height: auto` to preserve aspect
  ratio.
- Figures from the publisher are not rewritten into a different class; the
  element rules cover both generated and original figures.

The verifier reports image and drawing overflow separately and lists the
affected pages. This makes a media regression visible instead of collapsing
into a single count.

### Equation layout

Equations are detected before publisher classes are stripped. Detection accepts
three common conventions:

1. a figure or image carrying a math/equation/formula class;
2. MathML (`<math>`);
3. a figure containing exactly one image/MathML block and a parenthesised
   number (`(0.1)`, `[A.2]`).

Each detected equation is normalised to:

```html
<figure class="math-figure">
  <figcaption>
    <span class="math-spacer"></span>
    <p class="math-image"><img .../></p>
    <p class="math-label">(0.1)</p>
  </figcaption>
</figure>
```

The stylesheet turns the figcaption into a fixed three-cell table: the spacer
and number cells have equal widths, so the equation cell is centred on the
text column while the number is right-justified. Equations nested in a list
use a negative left margin equal to the list indent so they still centre on the
page rather than on the indented list content. MathML blocks use the same
centring cell without a number.

The verifier scans standalone parenthesised labels in the PDF. For each label
it finds the associated image (same line, or immediately above/below), then
checks that the label's right edge is on the text margin and the image centre
is on the page centre. Failures populate `equation_issues` and make `ok` false.

Block MathML is converted to a `span.math-block` with wrappable centred text.
WeasyPrint does not lay out every MathML table, and the plain text fallback
would otherwise become one unbreakable line that runs past the page edge.

### Code recovery and long-line normalisation

`render/html.py` repairs three publisher defects before styling:

- runs of consecutive code-like paragraphs become one `div.code-block`;
- a single flattened paragraph beginning with `#include`/`#define` is reflowed
  into C/C++ lines with brace-based indentation;
- non-breaking spaces are normalised to ordinary spaces, and dense rows of
  navigation links receive a `link-row` class so they wrap.

`ingest/epub.py` also sanitizes a working copy when the OPF manifest references
files absent from the archive, removing the dangling manifest and spine
entries. The book then renders with a warning instead of failing with a
`KeyError`.

### PDF-derived detection

The repair path is only selected for a strong signature:

- no real `<pre>` code plus at least five PDF-style code paragraphs; or
- at least 50 literal `●` paragraph bullets; or
- no `<h2>` hierarchy and multiple `<h1>` documents.

A normal publisher bullet (`•`) is not evidence of a damaged PDF-derived
source. This prevents ordinary books with large bullet lists or multiple
heading levels from being incorrectly reconstructed.

### Batch

`convert_many()` runs `convert()` sequentially. It records success, failure,
elapsed time and a target path for each item. `--output-dir` collects outputs
and disambiguates duplicate stems with `-2`, `-3`; without it each selected
format is written beside its source. `--fail-fast` stops at the first failure; the default
continues and returns a non-zero exit status at the end.

---

## 8. Agentic repair

**UML sequence diagram — skill-guided feedback pass.**

```mermaid
sequenceDiagram
    autonumber
    actor O as Operator
    participant P as pipeline.convert
    participant AR as AgentReviewer
    participant S as skill.py
    participant L as LLMClient
    participant B as Book
    participant M as Model endpoint

    O->>P: convert(..., agent=true, agent_prompt="feedback")
    P->>AR: review(book, extra_prompt)
    AR->>S: load_skill_guide()
    S-->>AR: SKILL.md or AGENT_GUIDE.md fallback
    AR->>B: collect ambiguous candidates
    Note over AR,B: suspicious headings, unknown code languages,<br/>paragraphs that strongly look like code
    AR->>L: chat(system=skill guide, user=candidates + feedback)
    L->>M: OpenAI-compatible / Ollama chat
    M-->>L: JSON decisions
    L-->>AR: set_text / set_language / make_code / keep
    AR->>B: apply valid, kind-compatible decisions
    AR-->>P: AgentReviewResult
    P->>P: render deterministic output
```

The agent is deliberately constrained:

- It cannot rewrite body prose.
- It cannot change styles, margins or page setup.
- Actions are validated against candidate kind (`set_text` only on titles or
  headings, `set_language` only on code-language candidates, `make_code` only on
  code-like paragraphs).
- Malformed JSON, unknown ids and `keep` are ignored.
- If no model is reachable, conversion continues with a warning.

### Post-render layout reflection

**UML sequence diagram — verification-driven layout repair.**

```mermaid
sequenceDiagram
    autonumber
    participant P as pipeline.convert
    participant R as render_book
    participant V as verify_pdf
    participant AR as AgentReviewer
    participant L as LLMClient
    participant M as Model endpoint

    P->>R: render (media_guard=false)
    R->>V: verify media/text
    V-->>R: VerifyResult(media_out=[...])
    R-->>P: RenderResult
    alt media outside and agent enabled
        P->>AR: review_layout(verification, agent_prompt)
        AR->>L: chat(layout policy, metrics)
        L->>M: model call
        M-->>L: ["fit_media"] or []
        L-->>AR: safe action
        AR-->>P: LayoutReviewResult
        opt fit_media or align_equations
            P->>R: re-render with media_guard / math_guard
            R->>V: verify again
            V-->>R: VerifyResult
            R-->>P: guarded RenderResult
        end
    end
    P-->>P: strict check, warnings, ConversionResult
```

The layout review is deliberately separate from the structural pass. It only
receives post-render verification, may choose only `fit_media` or
`align_equations`, and never edits prose or arbitrary CSS. `media_guard` and
`math_guard` are second stylesheets with `!important` rules; they are applied
only for the retry, so normal output keeps the base typography.

---

## 9. MCP / agent-shell integration

**UML sequence diagram — host-driven tool loop.**

```mermaid
sequenceDiagram
    autonumber
    actor O as Operator
    participant H as Agent host (OpenCode)
    participant M as ebook2pdf MCP server
    participant P as pipeline
    participant V as verify/roundtrip

    O->>H: "convert this book; use feedback ..."
    H->>M: initialize
    M-->>H: tools + userguide resource
    H->>M: inspect_book(source)
    M->>P: inspect_source()
    P-->>M: Book summary
    M-->>H: JSON metadata/chapters
    opt need content
        H->>M: read_chapter(source, index)
        M-->>H: chapter text
    end
    H->>M: convert_book(source, agent=true, agent_prompt=feedback)
    M->>P: convert()
    P-->>M: ConversionResult
    M-->>H: JSON result + verification
    H->>M: verify_pdf(output)
    M->>V: verify_pdf()
    V-->>M: VerifyResult
    M-->>H: JSON result
    H-->>O: summary and path
```

The MCP server is a thin adapter; it does not implement a second agent loop.
OpenCode/Claude owns the conversation and tool choice. Stdout is reserved for
JSON-RPC; diagnostics are sent to stderr.

---

## 10. GUI architecture

**UML component/class view.** The Qt SDI front end presents conversion,
web-fetch and journal workspaces while calling the same core services.

```mermaid
flowchart LR
    Dispatcher["gui.launch_gui()"]
    Qt["qt_gui<br/>QMainWindow + tabs + dock + QThread"]
    Pipeline["pipeline.convert_many"]
    Fetch["fetch.fetch_to_output"]
    Journal["learning.py<br/>local JSONL + sanitized export"]

    Dispatcher --> Qt
    Qt --> Pipeline
    Qt --> Fetch
    Qt --> Journal
```

- The Qt-only **SDI** uses Convert, Fetch and Learning Journal tabs; File, Run,
  Tools, View and Help menus; a text toolbar; and a dockable Activity panel.
- `QThread`/signals keep conversion batches and network fetches off the GUI
  thread. The fetch workspace always honors robots.txt and bounded limits.
- The learning journal records only explicit user/agent-curated resolutions,
  sanitizes common identifiers before local storage, and exports verified
  lessons only.
- The `qEbook2pdf` console script forwards to `ebook2pdf gui`, so the GUI can
  be launched without the subcommand.
- GUI code never imports ingestion/rendering internals; it calls the conversion,
  fetch and journal services.

---

### Layout templates

`config.Style` is the single source of truth for the five built-in layouts.
Each style maps to:

- a CSS file in `src/ebook2pdf/styles/`;
- a human label used by the `styles` command;
- its page margins in `STYLE_MARGINS_CM`;
- its attachment right margin in `STYLE_ATTACHMENT_RIGHT_CM`.

`render/css.py` loads the file from `STYLE_FILES`; `render/book` uses the margin
maps for verification and PDF annotation placement. Adding a sixth layout is a
new enum value, CSS file, labels/margins entry, and a rendering test.

`style_detect.py` resolves `style=None` per book. Publisher metadata is checked
first, then title/author/source path, then the remaining metadata and copyright
text. Recognised publishers map to their template; unknown books fall back to
Manning. An explicit `ConvertOptions.style` bypasses detection.

| Style | Typography | Accent |
|-------|------------|--------|
| Manning | sans body | blue |
| O'Reilly | serif body, sans headings | green/black |
| Packt | sans body, left title page | orange |
| BPB | sans body, centred title page | navy/teal |
| Rheinwerk | serif body, sans headings, left title page | deep blue/orange |
| Wiley | serif body, Source Sans headings | navy/blue |
| CRC Press | serif body | scholarly blue |
| IOP Publishing | serif body, Franklin Gothic headings | teal |
| Leanpub | sans body | orange |
| Zavora | sans body | green |

## 11. Conversion lifecycle

**UML state diagram.** Failure at any stage returns a typed error or a batch
item error; batch mode can continue.

```mermaid
stateDiagram-v2
    [*] --> Validating
    Validating --> Rejected: missing input / output exists / unsupported
    Validating --> Ingesting: valid
    Ingesting --> Repairing: PDF-derived EPUB
    Ingesting --> Modeling: normal EPUB/HTML/Markdown
    Repairing --> Modeling
    Modeling --> AgentPass: agent/LLM requested
    AgentPass --> Rendering: done or skipped with warning
    Modeling --> Rendering: no model pass
    Rendering --> Attaching: attachments enabled
    Rendering --> Verifying: no attachments
    Attaching --> Verifying
    Verifying --> Complete: OK or non-strict warning
    Verifying --> Rejected: strict verification failure
    Complete --> [*]
    Rejected --> [*]
```

---

## 12. Deployment view

**UML deployment diagram (logical).** Everything runs locally; only optional
LLM calls leave the machine.

```mermaid
flowchart TD
    subgraph Workstation["User workstation"]
        Venv["Python venv / Debian package"]
        CLI["CLI process"]
        GUI["GUI process"]
        MCP["MCP stdio server"]
        FS["Local workdir + output PDFs"]
    end

    subgraph Host["Agent host"]
        OpenCode["OpenCode / MCP client"]
    end

    subgraph Services["Optional external services"]
        API["OpenAI-compatible endpoint"]
        Ollama["Local Ollama"]
    end

    subgraph Tools["Optional local tools"]
        Calibre["Calibre"]
        Pandoc["Pandoc"]
    end

    Venv --> CLI
    Venv --> GUI
    Venv --> MCP
    OpenCode -->|stdio| MCP
    CLI --> FS
    GUI --> FS
    MCP --> FS
    CLI --> Calibre
    MCP --> Calibre
    CLI --> Pandoc
    CLI --> API
    MCP --> API
    CLI --> Ollama
    MCP --> Ollama
```

### Packaging

- `pyproject.toml`: setuptools + `src/` layout, optional `gui`/`mcp` extras.
- `debian/`: `dh-python`/`pybuild`; `debian/rules` prefers `/usr/bin` so a
  mise-managed `python3` shim does not break the system interpreter.
- Runtime Debian dependencies are explicit; Calibre/Pandoc are recommendations,
  PySide6 is optional and available through the `gui` extra.

---

## 13. Verification and round-trip design

**UML activity diagram — quality gates.**

```mermaid
flowchart TD
    A["PDF rendered"] --> B["verify_pdf"]
    B --> C{"text below bottom?"}
    C -->|yes| F["FAIL"]
    C -->|no| D{"text outside left/right or page edge?"}
    D -->|yes| F
    D -->|no| E{"image/drawing outside text box?"}
    E -->|yes| F
    E -->|no| G["PASS"]
    A --> H["roundtrip: source text + code coverage"]
    H --> I{"thresholds met?"}
    I -->|yes| J["coverage OK"]
    I -->|no| K["report missing tokens/code"]
```

- `verify_pdf` checks text spans, images, table borders and other drawings
  against the configured margins. Annotation appearance streams outside the page
  are ignored. Justified text is allowed a 3 pt optical overhang; media and
  page-edge checks keep the tighter 0.5 pt tolerance.
- `roundtrip` compares normalized source tokens and code-block samples with text
  extracted by PyMuPDF. Default thresholds: 95% text, 90% code.
- Test fixtures are synthetic and deterministic; the default suite needs no
  network or external ebook.

---

## 14. Error handling

| Condition | Behavior |
|-----------|----------|
| Unsupported extension | `UnsupportedFormatError` with supported list. |
| Missing Calibre | `MissingToolError` with install hint. |
| Calibre failure/timeout | `ConversionError` with captured stderr. |
| Render failure | `RenderError` (from WeasyPrint) surfaced to the front end. |
| Verification failure with `strict` | `VerificationError`; otherwise warning/report. |
| Agent/LLM unreachable | Warning; deterministic conversion continues. |
| Malformed agent JSON | Ignored; warning; no partial destructive edits. |
| Batch item failure | Recorded; next item continues unless `--fail-fast`. |
| Existing output without `force` | `Ebook2PDFError`; caller must opt in. |

---

## 15. Security and privacy

- The tool is offline by default. Network access occurs only for URLs, remote
  images, or an explicitly enabled LLM/Ollama pass.
- API credentials come from environment variables/`.env`; they are never
  written to PDFs or logs.
- MCP tools write only to caller-supplied paths; `force=false` is the default.
- The skill guide and agent feedback are prompt text, not executable code.
- Calibre and Pandoc are external processes invoked with argument lists (no
  shell interpolation).
- The PDF attachment mechanism embeds source code; review whether that is
  appropriate before distributing a PDF.

---

## 16. Versioning and change management

The package version lives in `pyproject.toml` and
`src/ebook2pdf/__init__.py`. `ebook2pdf version` and `doctor` report it.

When changing behavior:

1. Update the affected module and tests.
2. Run `mise run test`, `mise run lint`, `mise run typecheck`.
3. Update this document if a UML view, interface or invariant changed.
4. Bump this document's revision table even when the application version is
   unchanged.
5. Bump the application version only for a release, not every design edit.

`debian/changelog` tracks packaged releases; `doc/MCP.md` and
`doc/ROUNDTRIP.md` are focused operational notes.

---

## 17. Package and traceability map

| Design element | Implementation |
|----------------|----------------|
| Front ends | `src/ebook2pdf/cli.py`, `gui.py`, `qt_gui.py`, `mcp_server.py` |
| Orchestration | `src/ebook2pdf/pipeline.py` |
| Web fetching | `src/ebook2pdf/fetch.py` |
| Domain | `src/ebook2pdf/model.py` |
| Input detection/readers | `src/ebook2pdf/ingest/` |
| Output format selection and writers | `src/ebook2pdf/exporters/` |
| PDF-derived repair | `src/ebook2pdf/ingest/repair.py` |
| PDF HTML preparation/ToC and rendering | `src/ebook2pdf/render/` |
| Styles | `src/ebook2pdf/styles/*.css` — Manning, O'Reilly, Packt, BPB, Rheinwerk, Wiley, CRC, IOP, Leanpub, Zavora |
| Style detection | `src/ebook2pdf/style_detect.py` |
| Attachments | `src/ebook2pdf/render/attachments.py` |
| LLM + agent | `src/ebook2pdf/llm.py`, `agent.py`, `skill.py` |
| Reviewed lessons | `src/ebook2pdf/learning.py` |
| Margin checks | `src/ebook2pdf/verify.py` |
| Coverage checks | `src/ebook2pdf/roundtrip.py` |
| Diagnostics | `src/ebook2pdf/diagnostics.py` |
| Tests | `tests/` |
| MCP operations | `doc/MCP.md` |
| MCP tutorial | `doc/MCP-TUTORIAL.md` |
| Round-trip methodology | `doc/ROUNDTRIP.md` |

---

## 18. Known limitations

- Source truncations cannot be reconstructed.
- PDF→EPUB through Calibre is convenience, not fidelity.
- WeasyPrint has no JavaScript; PDF attachments are the portable save mechanism.
- The optional Qt GUI is still a focused utility application; the CLI remains the primary interface.
- Long conversions block a single MCP tool call; hosts should inspect first.
- Agent output is only as good as the model and skill guide; the deterministic
  pipeline remains the authority.

---

## 19. Diagram maintenance

All diagrams are Mermaid UML embedded in this Markdown file, so they render on
GitHub/GitLab and in VS Code with a Mermaid extension. When a diagram changes:

1. Keep the diagram title/description aligned with the section.
2. Update the package/traceability table if modules move.
3. Re-render visually and check that no node name contains unescaped Mermaid
   syntax such as `(`, `)`, `:` inside unquoted labels.
4. Add a revision row above.
