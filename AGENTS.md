# AGENTS.md

- Create a python project for converting / reformatting ebooks of most formats
  (e.g., those supported by Calibre tools) to cleaned up/fixed, well formatted
  and layedout PDF format.
- Able to use Manning "in Action" series (without the branding) and O'Reilly
  Programming book formats. Manning as default, O'Reilly format as an option
- Able to use the skills from ~/.config/opencode/skills/ebook-to-pdf/ as a guide
  to the design and feature set / requirements.
- Implemented as deterministic python algorithms to the extent possible, but
  able to make use of LLM models when available.
- Use EBOOK2PDF_API_KEY, EBOOK2PDF_API_URL and EBOOK2PDF_API_MODEL environment
  variables for the OPENAI compatible model(s)
- Shall check for reachable local ollama LLMs as fallaback
- Design such that the implementation can have both a modular CLI as well as a
  functional GUI. But start with the CLI.
- Have extensive help system, with usage information, examples etc. that will
  obviate the need for Userguide!
- The main target is poorly formatted programming and technical books.
- Shall implement strong roundtrip testing, to improve the conversion accuracy
  as much as possible.
- Shall use ~/dotfiles prj utlity and make use of the mise + uv flow. Provide
  convenient task runners to aid the development.
- Shall provide debian packaging support from the go!
