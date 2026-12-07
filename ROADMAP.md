# pdfreader Roadmap

This roadmap keeps `pdfreader` focused on reading and extracting data from PDF
documents. Work is split into an issue-resolution lane and a performance lane,
with shared quality gates for compatibility, tests, and releases.

## Working principles

- Preserve backward compatibility unless a change is explicitly scheduled for
  a major or minor release with a documented migration path.
- Add a focused regression test for every bug fix. Add doctests when they are
  the clearest executable documentation for a public parser or API behavior.
- Turn contributed PDF samples into minimized, redistributable fixtures before
  relying on them in the permanent test suite.
- Benchmark before optimizing and compare semantic output as well as runtime.
- Keep PDF creation, editing, rasterization, and GUI work outside the core
  reader unless a separate design explicitly expands the project scope.

## Development and release flow

- Deliver each issue fix, performance improvement, and maintenance change in a
  separate focused pull request without changing the release version.
- Build an unreleased development artifact for each pull request so changes can
  be tested together without publishing them to PyPI.
- Use an alpha or beta integration branch only to combine selected, reviewed
  pull requests for broader compatibility and performance testing.
- After the selected changes are stable, use one release pull request to update
  the version and changelog once. PyPI publication happens only from the final
  GitHub release, never from an improvement pull request.

## Foundation

1. Restore a green test and documentation baseline.
2. Replace deprecated packaging and test entry points with modern equivalents.
3. Restore GitHub Actions coverage for supported Python versions, documentation,
   linting, package builds, and security scanning.
4. Establish reproducible parsing, rendering, and peak-memory benchmarks.
5. Review the two open pull requests with focused regression coverage.

## Lane A: Issue resolution

### Priority 0: correctness

- **#98 — LZW image extraction:** support the end-of-information code and
  verify the decoded image contents rather than merely suppressing exceptions.
- **#107 — recursive representation:** reproduce on the affected and current
  releases, then either close with evidence or make object representation and
  traversal cycle-safe.

### Priority 1: bounded features

- **#102 — CCITT Group 3:** implement pure one-dimensional (`K = 0`) decoding
  with coverage for dimensions, byte alignment, polarity, and malformed data.
- **#76 — page annotations:** expose annotations on `SimpleCanvas` while
  retaining the viewer property through a deprecation period.

### Priority 2: clarified APIs

- **#195 — AcroForm fields:** `PDFDocument.form` and `PDFDocument.form_fields`
  report interactive fields, values, options, flags and widget pages and
  rectangles, as stored. Filling, flattening, validating and XFA remain out of
  scope.
- **#268 — image masks:** `to_Pillow(apply_mask=True)` returns an RGBA image
  for soft masks, stencil masks, colour-key masks (16-bit images included) and
  the opacity channel of JPEG 2000 images (`/SMaskInData`). JPEG 2000 `/Decode`
  is ignored, as the specification requires. `CalGray` and `CalRGB` are
  approximated in sRGB and the `ICCBased` `Range` is applied; sampled functions
  with `Order 3` are read as linear. ICC profile conversion (it would need a
  colour management dependency) and JBIG2 decoding stay out of scope; see the
  issue.
- **#196 — embedded files:** `PDFDocument.attachments` lists the files of the
  name tree, file attachment annotations and `/AF` entries with their metadata,
  and decodes their bytes lazily under a size limit with size and checksum
  diagnostics; `PDFDocument.portfolio` reports the collection schema and
  per-file values. Related files, portfolio folders and `/AF` of other objects
  remain follow-up work.
- **#54 — signatures:** `PDFDocument.signatures` reports signature fields,
  metadata, byte ranges, coverage of the file, raw signature contents and the
  certificates they hold, as stored. Cryptographic validation remains a
  separate, later phase.
- **#142 — PDF 2.0:** version 0.1.16 documents and tests file-header
  recognition. Continue expanding the capability matrix and split concrete
  failing features into reproducible issues instead of treating the version as
  one indivisible change.

### Triage or separate projects

- **#108 — vector figures:** consider structured graphics-operator extraction;
  a complete rasterizer is outside the core reader.
- **#140 — visual page:** separate documentation translation from GUI work.
- **#58 — PDF editing:** retain as a major-version design topic because editing
  conflicts with the current read-only scope.

## Lane B: performance

The measured performance work delivered in 0.2.0 covered decoder and CMap
reuse, parser buffering, page navigation, memory controls, and object lookup.

1. **Decoder and CMap reuse**
   - Avoid parsing the same font CMap more than once per document.
   - Eliminate duplicate encoding discovery during decoder construction.
   - Replace quadratic front-of-list operations in text decoding.
2. **Parser buffering**
   - Add bulk reads and chunk searches while preserving parser state semantics.
   - Replace byte-at-a-time inline-image accumulation with boundary-aware scans.
   - Bound retained buffer data for large sequential documents.
3. **Page navigation and memory**
   - Avoid restarting page-tree traversal from page one for each navigation.
   - Make rendered-canvas caching bounded or configurable.
4. **Object lookup**
   - Reduce repeated brute-force scans by reusing registry offsets and measured
     lookup results without weakening malformed-document recovery.

## Initial performance targets

Using the repository's bundled fixtures on one pinned benchmark environment:

- Render the tutorial fixture at least twice as fast.
- Render the form fixture at least three times as fast.
- Keep extracted strings, text content, images, and page counts unchanged unless
  an approved correctness fix intentionally changes them.
- Keep peak memory bounded as the number of iterated pages increases.

## Release sequence

Both releases below are published (see `CHANGELOG.txt` for the authoritative
list of changes). The issue numbers and lanes above are plans and priorities,
not commitments or a delivery schedule; check the GitHub issue tracker for the
current state of each item.

- **0.1.16 (released):** test and packaging foundation, parser and decoder correctness
  fixes, CCITT Group 3 support, and backward-compatible annotations and grouped
  text APIs, plus documented and tested PDF 2.0 header recognition.
- **0.2.0 (released):** decoder and parser performance improvements, bounded caches,
  structured glyph diagnostics, custom glyph resolution policies, correctness
  fixes, and the documented PDF 2.0 compatibility boundary.
