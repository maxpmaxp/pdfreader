pdfreader benchmarks
====================

This directory contains reproducible benchmarks for the bundled tutorial and
form PDFs and for deterministic PDFs generated in memory. The benchmark
tooling is not included in the installed ``pdfreader`` package and adds no
runtime dependency. It neither downloads documents nor invokes another PDF
library or command-line tool.

Running the benchmarks
----------------------

Use Python 3.14.10, matching the pinned CI image, to install the benchmark
environment and run the measurements::

    python -m pip install --requirement benchmarks/requirements.txt
    python benchmarks/run.py --repeat 3 --output benchmark-results.json

To measure the opt-in mapped-input path for a local PDF, add ``--use-mmap``.
The result records whether the worker actually mapped the input; in-memory
bundled fixtures continue to use the safe ordinary-I/O fallback::

    python benchmarks/run.py --external /path/to/large.pdf \
        --external-pages 1,100,200 --external-random-count 25 \
        --use-mmap --repeat 5 --output mapped-results.json

Mapped input snapshots the complete file before measuring parser work. Compare
the reported open time, peak memory, random navigation, traversal, and full
extraction results with ordinary mode; the option is not assumed to improve
every document or workload.

When ``--external`` is supplied without ``--case``, the harness also runs the
full-render case. It renders every page and retains every canvas for semantic
comparison, so select individual cases explicitly for very large PDFs when a
full-extraction measurement is not appropriate.

Parser boundary scans have a separate deterministic microbenchmark so the
malformed-stream recovery and inline-image paths can be measured without a
large binary fixture::

    python benchmarks/boundary_scans.py --repeat 5 --size 262144

Each case reports a content length and SHA-256 digest. The malformed-stream
case also reports how often its compatibility fallback was used.
Set ``PDFREADER_BENCHMARK_PROJECT_ROOT`` to a merge-base worktree to run the
same benchmark script against that checkout.

Use ``--check-only`` to validate each fixture's semantic output once without
the separate peak-memory pass. Use ``--list`` to inspect the available cases.

The generated cases cover performance shapes that small example documents do
not exercise:

``initialize_xref_heavy``
    Initializes a PDF with 20,001 xref entries.

``render_large_stream``
    Renders a page containing a deterministic 2 MiB content stream.

``enumerate_deep_page_tree``
    Enumerates 128 pages below a 48-level page-tree chain.

``navigate_deep_page_tree``
    Navigates within a separate 256-page tree to pages 200, 100, and 200 again
    to measure progressive page-tree discovery and reuse across 16 leaf nodes.

``resolve_object_stream``
    Resolves selected objects from a PDF 1.5 object stream containing 256
    compressed objects.

``resolve_full_object_stream``
    Resolves all 256 objects from the same stream to catch repeated decoding
    or other full-traversal regressions.

``resolve_bounded_object_stream``
    Resolves the same 256 objects while retaining at most 8 resolved wrappers
    and 16 registry values. Its semantic digest must match the unlimited case.

``selective_resource_resolution``
    Builds a page with 48 fonts and 48 image XObjects, then compares full
    resource materialization with the text intent resolving only its used
    font. The deterministic result records the 95-object reduction.

``stream_pages_text``
    Streams the 12-page tutorial through ``SimplePDFViewer.stream_pages`` with
    the ``text`` category and records per-page string counts and text digests.

``parse_tutorial_mapped``
    Runs the ``parse_tutorial`` workload with ``use_mmap=True`` on the on-disk
    fixture. Its semantic digest must equal ``parse_tutorial``; the result's
    ``input_mapped`` statistic records whether the platform actually mapped the
    file.

``reopen_with_persistent_index``
    Builds and saves a persistent index outside the timed region, then times
    reopening the 128-page deep-tree fixture with it and enumerating the pages.
    The semantic facts require the index to have been ``loaded``, so silent
    fallback to ordinary parsing fails the check. ``repeat_open.py`` (below)
    remains the tool for first-open versus repeat-open timing comparisons.

``decode_ccitt_group4``
    Decodes a generated 1240 x 1754 Group 4 image that resembles a scanned text
    page (``/CCITTFaxDecode`` through ``Stream.filtered``). The encoder is the
    independent reference encoder in ``benchmarks/ccitt_encoder.py`` and the
    semantic digest covers the decoded bits, so a faster decoder must produce
    byte-identical rows. The case does not exist in older checkouts, so
    ``compare.py`` lists it without a delta for the change that added it.

The generator source is committed, but the resulting PDFs are not. Fixture
lengths and SHA-256 hashes are checked so accidental generator changes fail
before measurements are accepted.

Every runtime sample runs in a fresh Python process with ``PYTHONHASHSEED=0``.
The output records individual runtimes, their median, peak Python allocations,
maximum resident set size when the platform exposes it, fixture sizes and
hashes, Python version, and platform details. It also reports xref section and
entry counts, registry and resolved-object counts, viewer page, canvas, and
decoder cache sizes, and page-tree discovery counters when those structures
exist. Object-stream measurements include indexed, parsed, cached, and
decoded-payload eviction counts.
The bounded-object case also reports cache limits and eviction counters so a
regression that retains the whole scan is visible in benchmark artifacts.

Repeat-open profiling
---------------------

Use the separate repeat-open benchmark to compare ordinary first-open parsing
with an explicitly saved and validated sidecar index::

    python benchmarks/repeat_open.py --repeat 5 \
        --output repeat-open-results.json

It measures the deterministic xref-heavy and deep-page-tree fixtures plus the
bundled tutorial PDF. The result includes first-open and repeated-open samples,
index construction and publication costs, fixture sizes, and a semantic
digest. Timing is advisory; a semantic mismatch fails the command. The
sidecar is created in a temporary directory and is not part of repository
history.

The benchmark workflow also pins the Python container image. The requirements
file is a benchmark-environment lock for the project's existing runtime
dependencies; it is not an installed package extra.
The machine-readable result uses schema version 2 and records the tested
revision, pull-request head when available, workload cases, repeat count, and
measurement configuration. ``compare.py`` continues to accept retained schema
version 1 results.

Semantic checks
---------------

``expected.json`` stores fixture hashes, compact human-readable facts, and a
digest of canonical parser or renderer output. Render summaries cover decoded
strings, text content, forms, image metadata, and encoded image bytes. They do
not decode image streams, so decoder correctness remains covered by focused
filter tests rather than this performance harness.

An output change fails the benchmark command. Update ``expected.json`` only
when a separately reviewed correctness change intentionally changes output.

Comparing an optimization
-------------------------

Run the same command for the merge base and candidate commit in the same pinned
environment. For example, from a feature worktree::

    base=$(git merge-base HEAD origin/master)
    git worktree add /tmp/pdfreader-benchmark-base "$base"
    (cd /tmp/pdfreader-benchmark-base && /path/to/python benchmarks/run.py \
        --repeat 5 --output /tmp/pdfreader-base.json)
    python benchmarks/run.py --repeat 5 --output /tmp/pdfreader-candidate.json
    python benchmarks/compare.py /tmp/pdfreader-base.json \
        /tmp/pdfreader-candidate.json --output /tmp/pdfreader-comparison.json
    git worktree remove /tmp/pdfreader-benchmark-base

``compare.py`` reports relative runtime, peak Python allocation, and RSS
changes plus semantic compatibility. It deliberately has no timing failure
threshold: shared CI runners are too noisy for an absolute performance gate.
It rejects results with different fixture digests, Python versions,
implementations, or platform descriptions instead of presenting invalid
deltas.
The GitHub Actions workflow retains the candidate JSON as a development
artifact for inspection. Compare individual samples and medians only when both
revisions ran on the same machine and interpreter.

CI history and pull requests
----------------------------

Successful ``master`` benchmark runs copy their raw JSON result to the
repository-owned ``benchmark-history`` branch under
``results/<commit-sha>.json``. This keeps historical results available without
an external performance service. The workflow also retains the raw result as a
90-day Actions artifact for convenient download and investigation.

For a pull request, CI looks up the result for the exact ``master`` base SHA
from that history branch and writes a concise comparison to the job summary
and a report artifact. History is written only for ``master`` pushes that match
the workflow's path filter, so when the base commit has no result CI walks the
first-parent ancestors (at most 25 commits) and uses the nearest one that has a
result; the report label names that commit and its distance from the base. If
no result is found the report says so explicitly and remains advisory; CI does not rerun the baseline or fail on
noisy timing and memory measurements. Semantic changes remain visible in the
comparison.

The history publisher runs only after a trusted push to ``master``. Pull
requests use read-only access and do not modify the repository, including
pull requests from forks.

``tracemalloc`` measures Python allocations and adds overhead, so the harness
uses a separate process for peak-memory measurement. Maximum resident set size
includes interpreter and native-library allocations and is most useful when
comparing two revisions on the same operating system.

The CI benchmark runs on a single pinned Python (3.14). Comparisons require
matching Python and platform details and are refused otherwise, and history is
keyed by commit SHA only, so a second interpreter would need its own history
namespace; that is deliberately not done for an advisory job. Run the harness
locally under another interpreter to compare like with like.

Measuring an external large PDF
-------------------------------

Pass a local file explicitly to measure initialization, complete page
enumeration, complete extraction, selected-page rendering, and deterministic
random navigation::

    python benchmarks/run.py --external /path/to/large.pdf \
        --external-pages 1,100,200 --external-random-count 25 \
        --repeat 5 --output external-results.json

The command reads the supplied path locally. It does not copy the PDF into the
repository, download a document, or record the original path in the result.
Only the basename, byte length, and SHA-256 digest identify the input.

For the public files referenced by issues #40 and #106, download the document
yourself and pass its local path to ``--external``. This keeps third-party
documents and network availability out of repository history and CI.

The initialization timer covers ``PDFDocument`` construction. Enumeration is
timed after document construction. Selected rendering is timed after viewer
construction and includes page navigation and rendering. Random navigation is
timed after viewer construction, uses seed ``0``, and does not render pages.
The separate memory sample covers the complete worker workload, including the
setup needed to reach the measured phase.
