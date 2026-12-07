.. meta::
   :description: Process large PDF files in Python with pdfreader lazy object lookup, indexed page navigation, bounded caches, and cache statistics.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Process large PDFs with lazy lookups and bounded caches
   :og:description: Tune pdfreader memory retention for large documents, sequential extraction, and long-running Python services.
   :og:site_name: pdfreader documentation
   :og:type: article

Process large PDF files with bounded caches
===========================================

pdfreader resolves PDF objects and page-tree paths only when an application
requests them. It indexes cross-reference information for direct lookup,
reuses decoded fonts and CMaps, and reads compressed object-stream entries on
demand. These behaviors require no configuration and avoid repeated full-file
or full-tree scans during common navigation and extraction tasks.

The historical default keeps every resolved object, visited page, parsed font
decoder, CMap, and rendered canvas available for reuse. That remains the
default for backward compatibility and can avoid reloading values when a
document is revisited. Large sequential scans and long-running services can
instead trade some repeat parsing for predictable entry-count limits. Runtime
and memory depend on the document and access pattern; measure a representative
workload before choosing limits.

Use the file-backed interface
-----------------------------

Pass an open, seekable binary stream, or a path, and keep the stream open for
the lifetime of the document or viewer. A path is opened (and closed) by the
document or viewer itself. Avoid reading a large file into ``BytesIO`` unless
the application already needs the complete file in memory. Reads are lazy:
objects are located through the cross-reference data, and a stream body is read
in reads of up to 256 KiB, so a bogus ``/Length`` cannot force an allocation
larger than the bytes the file actually contains::

  from pdfreader import PDFDocument

  with open("large-document.pdf", "rb") as stream:
      document = PDFDocument(stream)
      page_200 = document.page(200)

``PDFDocument.page()`` uses one-based page numbers and progressively indexes
the page tree. A later lookup reuses already discovered paths. Iterating
``document.pages()`` extends the same index rather than starting another page
tree traversal.

The traversal is lenient about damaged trees. A ``/Kids`` entry that is not a
page or a page-tree node (a missing object, a number, a dictionary of another
type) is skipped with a logged warning, so later pages stay reachable. A
dictionary without ``/Type`` is a page-tree node when it has ``/Kids`` and a
page otherwise. A node that is listed more than once is a shared node, not a
cycle: its pages are counted once, at its first position, and later mentions
are skipped with a warning (visiting it again could multiply the work without
bound). Only a node that is its own ancestor raises
:class:`~pdfreader.exceptions.ParserException` (``Cyclic page tree``), and a
node whose own ``/Kids`` is missing or not an array also raises it. The page
number must be an integer; ``True`` or a float raises ``TypeError``. After
``close()``, ``page()``, ``pages()`` and ``metadata`` raise
:class:`~pdfreader.exceptions.NavigationException`.

Opt into memory-mapped input
----------------------------

For a local regular file, pass its path and enable ``use_mmap`` to give the
parser an independent memory-mapped random-access view. Mapping is disabled by
default and is skipped automatically for empty files, in-memory streams,
pipes, file objects that are not plain buffered or raw binary files,
unsupported platforms, or mapping failures. An open regular file object
(``open(path, "rb")``) is eligible too. The ordinary seek/read path
and its parsing behavior remain the fallback. The mapped path snapshots the
verified file bytes into a private mapping so a later source-file truncation
cannot invalidate parser reads. Despite the name, this is an in-memory
snapshot rather than a file-backed mapping: opening mapped input reads the file
twice (once to copy, once to compare the source with the copy), increases open
time, and keeps the whole file resident. It does **not** lower peak memory; choose it only when stable
random access over a file that may change underneath you matters more than
memory. Files larger than 256 MiB (``pdfreader.input.MAX_SNAPSHOT_BYTES``) are
not snapshotted and use ordinary reads. Use the benchmark results to decide
whether the tradeoff helps a particular workload.

A file-backed read-only mapping is intentionally not provided. Ordinary reads
are already lazy and use the operating system page cache. On a generated
128 MiB PDF (one page and one large stream, warm file cache, one machine),
opening it and looking up the first page took well under a millisecond with
ordinary reads and about 30 ms with ``use_mmap=True``, and the snapshot raised
peak resident memory by about 128 MiB while ordinary reads added almost none.
The numbers depend on the machine and the file cache; measure your own files.
A file-backed mapping would also let a
concurrent truncation of the file crash the whole process (SIGBUS on POSIX
systems) instead of raising an exception, and on Windows it locks the file
against replacement. Ordinary reads are the memory-lean choice; the snapshot is
for callers who need a stable copy of a file that may change::

  from pdfreader import PDFDocument, SimplePDFViewer

  with PDFDocument("large-document.pdf", use_mmap=True) as document:
      page_200 = document.page(200)

  with SimplePDFViewer("large-document.pdf", use_mmap=True) as viewer:
      viewer.render()

The document or viewer owns and closes a path opened this way. A caller-owned
file-like object remains caller-owned; closing the document releases only its
memory map. Close the document or viewer after all lazy lookups and extraction
are complete. Use the benchmark harness with ``--use-mmap`` to compare
initialization, traversal, random navigation, rendering, and peak memory on a
local PDF.

The external benchmark's default case set includes full-page rendering and
retains the rendered canvases for semantic comparison. Select individual cases
when measuring a very large PDF without that full-render memory cost.

Bound retained objects and canvases
-----------------------------------

Long-running services and sequential scans can opt into entry-count limits::

  from pdfreader import CacheLimits, SimplePDFViewer

  limits = CacheLimits(
      resolved_objects=512,
      registry_objects=1024,
      decoders=128,
      cmaps=128,
      pages=16,
      canvases=8,
  )

  with open("large-document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream, cache_limits=limits)
      for canvas in viewer:
          process(canvas)

Limits count entries rather than bytes. Recently used entries are retained;
older entries are evicted and reloaded from xref, object-stream, or recorded
file-offset metadata when needed. Eviction can add parsing work. It does not
turn image buffers, decoded streams, or application-owned objects into a hard
byte budget, so peak memory still needs workload-specific measurement.

Choose limits
-------------

Set only the limits relevant to the workload. Unspecified fields remain
unlimited. In particular, canvases containing images can be much larger than
text-only canvases, so a small ``canvases`` limit is useful for sequential
rendering. ``pages`` bounds page wrappers, while ``resolved_objects`` and
``registry_objects`` bound lower-level document values. ``decoders`` and
``cmaps`` apply to parsed font-decoding state.

A useful tuning sequence is:

#. Start with the defaults and record runtime and peak memory for a
   representative document.
#. For sequential rendering, limit ``canvases`` and ``pages`` first.
#. If retained memory still grows, limit ``resolved_objects`` and
   ``registry_objects``.
#. Limit ``decoders`` and ``cmaps`` only when documents contain many fonts or
   the process opens many different documents.
#. Inspect eviction and hit counters. Very high eviction with repeated page
   access may mean the corresponding limit is too small.

Inspect and clear caches
------------------------

``PDFDocument.cache_statistics`` reports resolved-object and registry cache
sizes, limits, hits, misses, and evictions. ``SimplePDFViewer`` adds page,
decoder/CMap, and canvas statistics::

  stats = viewer.cache_statistics
  print(stats["pages"])
  print(stats["document"]["registry_objects"])

Hit, miss, and eviction counters are ``None`` for historical unlimited
dictionaries and integers for opt-in bounded caches.

Use ``document.clear_caches()`` or ``viewer.clear_caches()`` to release cached
values explicitly. Clearing a viewer keeps its current page usable, but it
re-navigates to that page: the rendered canvas is reset, so call ``render()``
again before reading ``viewer.canvas``. Cached canvases and decoder state are
cleared. Lookup indexes remain available, so a later access does not restart a
brute-force scan.
``viewer.stream`` and ``viewer.resources`` are then rebuilt for the current
extraction mode; ``stream_pages`` (see :doc:`streaming`) leaves the viewer in
the same state after each record.

Bounded memory needs ``pages``
------------------------------

Bounded ``resolved_objects`` alone does not bound memory. With ``pages=None``
the page-tree index keeps the ``Page`` wrapper of every page it has discovered,
and each wrapper keeps the values resolved from it. This is the historical
behavior and is what makes repeated random page access cheap. Set ``pages`` to
bound page wrappers; the index then retains only compact references to
discovered pages. ``clear_caches()`` releases wrappers in either mode.

Threads
-------

Documents, viewers, and bounded caches are **not thread-safe**. A bounded
cache reorders entries on every read, so two threads reading the same
``PDFDocument`` or viewer can fail with a spurious ``KeyError`` or corrupt the
LRU order, even when no limit is hit. This is a contract, not a defect to be
worked around with locks inside the library: open one document or viewer per
thread (each with its own file object), or guard every access to a shared one
with your own lock. The same applies to ``stream_pages`` iterators.

Measure a large-document workload
---------------------------------

The source repository includes a deterministic benchmark harness for parser,
page-tree, rendering, object-stream, cache, and peak-memory workloads. It does
not download PDFs or invoke another PDF implementation. To measure a local
document without adding it to the repository::

  python benchmarks/run.py --external /path/to/large.pdf \
      --external-pages 1,100,200 --external-random-count 25 \
      --repeat 5 --output external-results.json

See the `benchmark guide
<https://github.com/maxpmaxp/pdfreader/blob/master/benchmarks/README.rst>`_ for
reproducibility requirements and safe base-versus-candidate comparisons.

Scanned documents
~~~~~~~~~~~~~~~~~

When a scanned page's pixels are requested (``Stream.filtered`` or
``to_Pillow()``), most of the time goes into decoding its ``CCITTFaxDecode``
image; rendering alone does not decode it. The decoder reads whole code words with lookup tables
and works on lists of changing elements instead of pixels, which makes a
5000 x 7000 Group 4 page about four times faster than before 0.4.0 and the
smaller pages of a typical fax at least as fast. Memory is bounded as before:
a bitmap of more than ``pdfreader.filters.ccittfax.MAX_COLUMNS`` columns,
``MAX_ROWS`` rows or ``MAX_PIXELS`` pixels is rejected before its rows are
packed (:doc:`safety-limits`). The benchmark case ``decode_ccitt_group4``
measures the decoder on a generated page.

Compatibility
-------------

``CacheLimits()`` leaves every limit as ``None`` and preserves the historical
unlimited behavior. Bounded mode is opt-in. It changes retention and may cause
an evicted object to be represented by a new Python wrapper when revisited.
The cache contract is intended to preserve decoded PDF values and extracted
output, but applications should still validate the fields that matter to them
when introducing new limits.

For sequential extraction that releases each page, see :doc:`streaming`; to
skip xref and page-tree work on repeated opens, see :doc:`persistent-index`.
For constructor parameters and statistics properties, see the
:doc:`api/document` and :doc:`api/viewer` references. For unresolved font codes
encountered during a large extraction job, continue with
:doc:`text-extraction`.
