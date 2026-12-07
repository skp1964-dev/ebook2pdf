# Round-trip testing

The purpose is to catch content loss introduced by ingestion, repair or
pagination. It is not a byte-for-byte comparison: PDF extraction reflows lines
and hyphenates.

## What is measured

`roundtrip.check_roundtrip(book, pdf)`:

1. Builds the source text from all chapters (`Book.plain_text()`).
2. Extracts all PDF text with PyMuPDF.
3. Normalises both: soft hyphens removed, end-of-line hyphenation joined,
   whitespace collapsed, case folded.
4. Computes token coverage over source tokens of length >= 4 (excluding a few
   markup words).
5. For every code block, checks the first 80 compacted characters and the last
   40 characters against the compacted PDF text.
6. Reports missing tokens and missing listing filenames.

Default thresholds: 95% text coverage, 90% code coverage. `ebook2pdf roundtrip`
exits non-zero below the configured thresholds.

## Test suite

- `tests/test_repair_and_render.py` converts a synthetic normal EPUB and a
  synthetic PDF-derived EPUB, then checks chapters, code panels, bullets,
  attachment ZIPs and margins.
- `tests/test_roundtrip.py` runs the coverage checker on a Markdown fixture.
- `tests/test_verify.py` checks that a deliberately wrong margin fails.
- `tests/test_cli.py` exercises help/format/style/version commands.
- `tests/test_detect_and_text.py` covers format detection, prose cleanup,
  language canonicalisation and chapter labels.

Synthetic books are generated in `tests/conftest.py`; no external eBooks or
network access are required for the default suite.

## Extending

When a source format adds a new artifact:

1. add a small fixture that reproduces it;
2. add a deterministic repair in `ingest/repair.py` or `ingest/text.py`;
3. run `mise run test` and `mise run roundtrip` on a representative book;
4. if the artifact is viewable but not extractable, document the limit instead
   of guessing.

The round-trip threshold should only be lowered when the source itself is
truncated. Do not hide real regressions by relaxing the threshold.
