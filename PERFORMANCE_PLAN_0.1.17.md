# pdfreader 0.1.17 Performance Plan

This release focuses on faster and more memory-efficient reading of large PDF
files while preserving public APIs and Python 3.6 through 3.14 compatibility.
Each implementation story will be delivered as a separate pull request without
changing the package version. A final release pull request will aggregate the
completed work and update the version once.

## Constraints

- Keep pdfreader's PDF parser self-sufficient. Do not add pypdf, pikepdf,
  PDFium, MuPDF, or another PDF engine as a runtime or optional backend.
- Do not delegate parsing, xref lookup, object resolution, page traversal, or
  content-stream interpretation to a third-party PDF library or native binary.
- Improve pdfreader's own Python implementation. Existing non-PDF codec and
  image dependencies may remain, but they must not become alternate PDF
  parsers.
- Preserve the existing file-like object API, lazy object behavior, extracted
  content, and object types unless a separately reviewed bug fix requires a
  documented correction.
- Preserve Python 3.6 through 3.14 support.
- Use standard-library data structures and I/O primitives for parser, lookup,
  and cache improvements.
- Keep third-party issue PDFs outside the repository. Permanent fixtures must
  be generated, minimized, or clearly redistributable.
- Benchmark before and after every optimization and require semantic output to
  remain unchanged.

## Baseline evidence

Measurements were taken on Python 3.14.6 from the 0.1.16 release commit. They
are local comparison baselines, not portable absolute thresholds.

| Workload | 0.1.16 baseline | Important observation |
| --- | ---: | --- |
| Parse bundled tutorial PDF | 0.367 s median | 15 pages; 30.5 MB peak Python allocations |
| Render bundled tutorial PDF | 4.067 s median | 6,111 extracted strings |
| Parse bundled form PDF | 0.652 s median | 8 pages; 14.2 MB peak Python allocations |
| Render bundled form PDF | 8.658 s median | 11,986 strings and 224 form instances |
| Initialize and enumerate issue #40 PDF | 0.306 s median | 5.4 MB, 217 pages, 219 resolved objects |
| Read a synthetic 2 MB stream through `Buffer.read()` | 0.560 s | 191 MB peak Python allocations |

Profiling the issue #40 PDF showed 7.6 million calls while reading 58,498 xref
entries. Most time was spent in byte-at-a-time `Buffer.current()` and
`Buffer.next()` calls.

Profiling the bundled form PDF showed 155 million calls. About 16 seconds of a
profiled 19-second render were spent constructing decoders and repeatedly
parsing CMaps. The render created 243 decoders, called CMap encoding discovery
486 times, and parsed CMaps 434 times.

The current test suite has 161 tests and approximately 78% overall coverage.
Coverage is lowest in several performance-sensitive modules:

- `pdfreader/document.py`: 53%
- `pdfreader/viewer/pdfviewer.py`: 65%
- `pdfreader/viewer/simple.py`: 67%
- `pdfreader/parsers/document.py`: 70%
- `pdfreader/codecs/decoder.py`: 75%
- `pdfreader/types/objects.py`: 79%

## Large-document corpus

The permanent benchmark suite will use generated or repository-owned fixtures.
The following issue files are useful for local, opt-in validation and must not
be committed automatically:

- [Issue #40](https://github.com/maxpmaxp/pdfreader/issues/40): a 5.4 MB,
  217-page PDF with 58,498 direct xref entries.
- [Issue #106](https://github.com/maxpmaxp/pdfreader/issues/106): a public
  479-page policy PDF that previously exposed a CMap overflow while rendering.
- [Issue #49](https://github.com/maxpmaxp/pdfreader/issues/49): an 80+ MB user
  document. The file was not shared, so its scale should be represented by
  generated xref-heavy and large-stream fixtures.

The benchmark CLI will accept an explicit external PDF path for local testing
without downloading files or adding them to repository history.

## Pull request sequence

### 1. Large-file benchmark foundation

- Add generated xref-heavy, large-stream, deeply nested page-tree, and object
  stream benchmark cases.
- Add opt-in external-file measurements for document initialization, complete
  page enumeration, selected-page rendering, and random navigation.
- Record file size, page count, runtime samples, peak Python allocations,
  maximum RSS, parsed object counts, cache sizes, and semantic digests.
- Add a comparison command that reports relative changes against a saved merge
  base result without failing on noisy absolute timings.
- Document how to reproduce the issue #40 and issue #106 measurements locally.

Acceptance:

- Existing semantic hashes remain unchanged.
- Generated large fixtures are deterministic and add little repository size.
- CI retains benchmark results without downloading third-party PDFs.

### 2. Bulk and bounded buffer I/O

- Replace byte-list construction in `Buffer.read()` and
  `Buffer.read_backward()` with direct slice and file reads.
- Replace repeated immutable buffer concatenation with a bounded sliding
  window while preserving forward, backward, reset, and saved-state behavior.
- Add chunk-search helpers used by token and boundary scanners.
- Remove the duplicate backward `seek()` and define behavior at block and EOF
  boundaries precisely.

Acceptance:

- At least 5x faster and 10x lower peak Python allocations for the generated
  2 MB stream benchmark on the same machine.
- Buffer memory remains bounded when reading a sequential stream much larger
  than the configured block size.
- Existing Buffer doctests plus new boundary, state restore, short-read, and
  backward-read tests pass on Python 3.6 and 3.14.

### 3. Xref parsing and lookup index

- Parse fixed-width direct xref rows in bulk instead of through generic
  byte-at-a-time token parsing.
- Build one newest-revision-wins lookup index across incremental xref sections,
  avoiding a scan of every xref section for each object lookup.
- Correct xref-stream `/Index` handling for every range pair, not only the
  first pair.
- Correct xref-stream row semantics: key type-2 entries by the compressed
  object's number derived from the current `/Index` range, retain the
  object-stream number separately, and apply the specification's type-1
  default when the first `/W` field is omitted.
- Remove duplicate work in `XRef.merge()` and retain malformed-document
  fallbacks behind focused regression tests.

Acceptance:

- At least 40% lower initialization time for the issue #40 PDF on the same
  benchmark environment.
- Direct, incremental, stream, compressed, free, missing, and malformed xref
  cases produce compatible results.
- Focused fixtures cover omitted type fields and type-2 entries in nonzero,
  gapped, multi-range `/Index` arrays whose compressed-object number differs
  from their object-stream number.
- Lookup complexity is constant with respect to the number of incremental xref
  sections after document initialization.

### 4. Document-scoped decoder and CMap reuse

- Remove the duplicate CMap/encoding discovery currently performed for every
  decoder construction.
- Cache decoders by the underlying font object identity, not merely the page's
  resource name.
- Cache parsed `ToUnicode` CMaps per document and share the cache with nested
  form viewers.
- Stop discarding safe decoder state on every page navigation.
- Keep caches document-local so separate documents cannot contaminate each
  other.

Acceptance:

- Render the bundled form fixture at least 3x faster than the 0.1.16 median.
- In the default mode, each distinct `ToUnicode` stream is parsed once per
  document. Bounded-cache mode may evict and later reparse a map.
- Existing semantic digests, strings, forms, and image metadata remain
  unchanged.

### 5. Linear-time CMap and text decoding

- Parse CMap sections in one forward pass rather than repeatedly rewinding and
  rescanning the entire stream for each section type.
- Replace front-of-list removal and repeated string concatenation in
  `CMAPDecoder` with indexed iteration and list joining.
- Replace repeated byte concatenation in names, numbers, hex strings, comments,
  and fallback stream scanning with `bytearray` or chunk-based accumulation.
- Preserve tolerant parsing behavior for malformed real-world CMaps.

Acceptance:

- CMap parsing and string decoding scale linearly with input length.
- The tutorial and form render targets remain green with identical semantic
  output.
- New tests cover variable-width codes, missing mappings, fallback decoding,
  and malformed ranges.

### 6. Lazy object streams and arrays

- Index object-stream headers once and parse compressed objects only when the
  referenced object is requested.
- Avoid registering every compressed object merely because one object stream
  was opened.
- Separate the compact object index from the decoded object-stream payload so
  the full decompressed bytes can be released after an object is parsed and
  recreated only when another object from that stream is requested.
- Remove duplicate eager resolution in `PDFDocument.build()` and
  `ArrayBasedObject`.
- Design lazy array access so indexing, slicing, iteration, containment,
  mutation, equality, and public list-like behavior remain compatible.
- Add instrumentation for parsed, cached, and evicted object counts.

Acceptance:

- Accessing one compressed object does not materialize unrelated objects from
  the same object stream.
- Lazy access returns the same public object types and values as 0.1.16.
- Compact index metadata grows linearly with the number of compressed objects;
  retained materialized-object payload grows only with accessed objects. Peak
  memory may include one decompressed object stream, but its decoded payload
  must not remain cached indefinitely.

### 7. Page-tree navigation index

- Build a compact page-tree index progressively and reuse it across navigation
  calls instead of restarting traversal from the root for every uncached page.
- Preserve lazy page construction: indexing must not resolve page contents,
  resources, annotations, or unrelated objects.
- Keep sequential iteration streaming-friendly and make random lookup reuse the
  already discovered page-tree path.
- Define index invalidation behavior for any supported page-tree mutation.

Acceptance:

- Visiting pages 200, 100, and 200 again does not traverse the first 199 pages
  for each lookup.
- Index memory is proportional to page-tree structure, not rendered page data.
- Sequential iteration, random navigation, missing pages, inherited page
  attributes, and deeply nested page trees remain compatible.

### 8. Cache correctness and bounded-cache options

- Fix stale `DictBasedObject` cache entries after set, delete, pop, update, and
  clear operations.
- Add optional LRU limits for resolved objects, parsed CMaps, pages, and
  rendered canvases using standard-library data structures.
- Bound `Registry.known_indirect_objects` value retention in bounded mode while
  preserving compact object offsets and xref metadata needed to reload an
  evicted object without brute-force rescanning.
- Preserve existing unbounded behavior by default in 0.1.17; bounded caches
  are explicitly enabled by constructor options.
- Provide cache clearing and statistics APIs useful for long-running services.
- Ensure cached canvases containing images do not cause unbounded growth when
  bounded caching is enabled.

Acceptance:

- Mutation never returns a stale cached value.
- Cache eviction changes performance and memory only, never extracted content.
- A sequential large-document scan in bounded mode does not retain every parsed
  dictionary and stream through the registry.
- Defaults remain backward compatible.

### 9. Parser boundary scans

- Use chunk searches for `startxref`, `%%EOF`, `endobj`, and `endstream` while
  preserving comments, incremental updates, and malformed-file recovery.
- Replace byte-at-a-time inline-image accumulation with a boundary-aware scan
  validated against false `EI` markers inside image data.
- Keep a small, explicit fallback path for malformed files and measure how
  often it is used.

Acceptance:

- Boundary scans are linear and do not retain the entire file.
- Existing malformed-stream and inline-image tests remain green.
- New adversarial tests cover tokens split across buffer blocks and token-like
  bytes inside binary content.

### 10. Correctness fixes discovered during profiling

Deliver each unrelated bug as its own focused pull request:

- Reopen and fix [issue #101](https://github.com/maxpmaxp/pdfreader/issues/101):
  DCT data is encoded JPEG data and must be opened as an image stream rather
  than passed to `PIL.Image.frombytes()` as raw pixels.
- Fix `StreamBasedObject.from_stream()` returning `None`.
- Fix object-wrapper mutation and cache invalidation defects.
- Add focused tests for multi-range xref streams and falsey indirect objects.
- Remove Python 3.14+ invalid-escape warnings in parser regular expressions.

### 11. Coverage, documentation, and release

- Require focused tests and performance evidence in every implementation pull
  request.
- Target at least 90% coverage for changed performance modules and at least
  82% overall coverage before the release pull request.
- Raise the configured coverage floor only after the new baseline is achieved
  across Python 3.6 through 3.14.
- Add a large-files guide covering lazy access, bounded caches, page iteration,
  external benchmark usage, and memory-conscious extraction patterns.
- Add doctests for public cache options and lazy lookup behavior when they are
  the clearest executable documentation.
- Update the changelog and version only in the final 0.1.17 release pull
  request.

## Release gates

- Python 3.6 through 3.14 unit tests, doctests, packaging, CodeQL, and benchmark
  semantic checks are green.
- No new runtime PDF engine or private package source is introduced.
- Every performance pull request includes merge-base and candidate benchmark
  artifacts from the same environment.
- No benchmark regression greater than 10% is accepted without an explained
  correctness or memory tradeoff.
- Large-file memory remains bounded for the documented bounded-cache mode.
- Public APIs remain compatible, and new tuning controls are optional.

## Recommended execution order

Start with the benchmark foundation, then implement decoder/CMap reuse and
bulk Buffer I/O as the first two measured optimizations. Xref indexing follows
the Buffer work. Lazy object streams, lazy arrays, the page-tree index, and
bounded caches build on those primitives. Parser boundary scans come last
because they are broader and carry the highest malformed-document compatibility
risk. Correctness fixes can ship independently whenever their focused
regression coverage is ready.
