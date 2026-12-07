# MCP / agent-shell integration

ebook2pdf can expose its pipeline as **Model Context Protocol tools**.  An MCP
host such as OpenCode, Claude Desktop or any other MCP client then owns the
conversation and tool loop; ebook2pdf supplies deterministic book operations.

This is the recommended way to “offload the whole flow” to an agent without
reimplementing a shell inside ebook2pdf.

For a hands-on walkthrough with real request/response examples, see
[`MCP-TUTORIAL.md`](MCP-TUTORIAL.md).

## Install the optional server

```bash
uv sync --extra mcp
# or
pip install 'ebook2pdf[mcp]'
```

`ebook2pdf mcp` serves MCP over **stdio**.  All diagnostics go to stderr; stdout
is reserved for JSON-RPC.

## OpenCode configuration

Add a local MCP server to your OpenCode configuration (the exact file depends
on the OpenCode version):

```json
{
  "mcpServers": {
    "ebook2pdf": {
      "type": "local",
      "command": ["ebook2pdf", "mcp"],
      "enabled": true
    }
  }
}
```

Older OpenCode configurations may nest this under `mcp.servers`; use whichever
form your OpenCode version reads.

For a source checkout, use the absolute venv script:

```json
{
  "mcpServers": {
    "ebook2pdf": {
      "type": "local",
      "command": [
        "/home/sysadmin/Projects/00-local/ebook2pdf/.venv/bin/ebook2pdf",
        "mcp"
      ],
      "enabled": true
    }
  }
}
```

Restart the host and ask it to inspect or convert a book.  The host will call
the tools below.

## Tools

| Tool | Purpose |
|------|---------|
| `list_formats` | Supported extensions and handling path. |
| `doctor` | Python/library/Calibre/Pandoc/GUI/LLM/skill checks. |
| `skill_info` | Which `ebook2pdf` skill file the repair agent will use. |
| `inspect_book` | Format, metadata, chapters and extraction warnings. |
| `read_chapter` | Read one chapter's text so the agent can inspect content. |
| `convert_book` | Convert one book; optional agent/feedback and overwrite. |
| `convert_batch` | Convert several books sequentially. |
| `verify_pdf` | Check text/media margins on a generated PDF. |
| `roundtrip_book` | Convert and measure source → PDF text/code coverage. |

There is also a resource:

- `ebook2pdf://userguide` — the complete packaged user guide.

All tool results are JSON text (and are valid JSON when the host reads the
text content).  Errors are returned as MCP tool errors that keep the original
message, so an agent can correct the call instead of guessing.

## Example agent flow

```text
inspect_book("/books/fastapi.epub")
convert_book("/books/fastapi.epub", output="/books/fastapi.pdf", agent=true,
             agent_prompt="Feedback from the previous run: ...")
verify_pdf("/books/fastapi.pdf")
```

Batch:

```text
convert_batch(["/books/a.epub", "/books/b.mobi"], output_dir="/books/out",
              force=true)
```

## Tutorial

[`MCP-TUTORIAL.md`](MCP-TUTORIAL.md) covers installation, OpenCode and Claude
Desktop configuration, every tool with sample JSON, agent feedback loops,
batch conversion, quality gates, a Python client, the MCP Inspector and
troubleshooting.

## Safety

- The tools write to the paths you give them.  Use `force=false` unless you
  mean to overwrite.
- The deterministic pipeline remains the authority; the agent pass only
  resolves ambiguous headings/code labels and never rewrites body prose.
- Long conversions block the tool call until finished.  Call `inspect_book`
  first when the input is uncertain.
- MCP is optional: the CLI, GUI and deterministic pipeline work without it.
