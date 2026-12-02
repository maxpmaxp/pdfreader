pdfreader benchmarks
====================

This directory contains reproducible, repository-only benchmarks for the
bundled tutorial and form PDF fixtures. The benchmark tooling is not included
in the installed ``pdfreader`` package and adds no runtime dependency.

Running the benchmarks
----------------------

Use Python 3.14.10, matching the pinned CI image, to install the benchmark
environment and run the measurements::

    python -m pip install --requirement benchmarks/requirements.txt
    python benchmarks/run.py --repeat 3 --output benchmark-results.json

Use ``--check-only`` to validate each fixture's semantic output once without
the separate peak-memory pass. Use ``--list`` to inspect the available cases.

Every runtime sample runs in a fresh Python process with ``PYTHONHASHSEED=0``.
The output records individual runtimes, their median, peak Python allocations,
maximum resident set size when the platform exposes it, fixture hashes, Python
version, and platform details.

The benchmark workflow also pins the Python container image. The requirements
file is a benchmark-environment lock for the project's existing runtime
dependencies; it is not an installed package extra.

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

Run the same command for the merge base and candidate commit in the same
pinned environment. Compare the individual samples and medians, not results
from different machines. Runtime and memory values are reported but do not
have pass/fail thresholds: shared CI runners are too noisy for an absolute
performance gate. The GitHub Actions workflow retains the JSON as a development
artifact for inspection.

``tracemalloc`` measures Python allocations and adds overhead, so the harness
uses a separate process for peak-memory measurement. Maximum resident set size
includes interpreter and native-library allocations and is most useful when
comparing two revisions on the same operating system.
