.. meta::
   :description: Opt-in sidecar index for repeated opens of one PDF in pdfreader: when it helps, when the full-file hash makes it no faster, plus validation and safety.
   :og:title: Persistent indexes for repeated PDF opens in pdfreader
   :og:description: Opt in to a versioned, pickle-free sidecar index that skips xref and page-tree scanning when the same PDF is opened again.
   :og:site_name: pdfreader documentation
   :og:type: article

Persistent indexes for repeated opens
=====================================

Use this page if one application opens the same PDF many times and you want to
measure whether a sidecar index saves time. A persistent index is an opt-in sidecar file that stores a PDF's xref locations
and page locations so a later open can skip xref parsing and page-tree
discovery. It does not help every workload: by default every indexed open still
reads the whole PDF to compute a SHA-256 digest, and an opt-in ``verify="fast"``
mode trades that cost for a weaker identity check. See
`When it helps and when it does not`_ and `Choosing a verification mode`_
before adopting it.

Applications that open the same PDF repeatedly can opt into a sidecar index.
The ordinary parser remains the default and pdfreader never creates a sidecar
unless the application passes a PersistentIndex and calls save_index
explicitly::

  from pdfreader import PDFDocument, PersistentIndex

  # Use an existing, application-owned writable cache directory.
  index = PersistentIndex("/var/cache/my-app/document.pdfreader-index")
  with open("document.pdf", "rb") as source:
      document = PDFDocument(source, index=index)
      pages = list(document.pages())
      document.save_index()

The sidecar is a versioned binary envelope with a bounded JSON header and
fixed-width xref records. It contains xref locations, trailer lookup metadata,
and completed page locations when every page location is an indirect
reference. It never contains executable objects, uses pickle, or mutates
after a reader loads it.

Validation and invalidation
---------------------------

Before an index is used, pdfreader checks the format version, parser version,
sidecar integrity digest, and the PDF identity selected by the ``verify`` mode
(by default the device and inode when available, byte size, nanosecond
modification time when available, and a SHA-256 digest of the complete PDF
contents). Sidecars written by another format version, or by an index with another
``verify`` mode, are rejected and ordinary parsing is used until the
application saves a new one (the current format version is
``PersistentIndex.format_version``, ``2``). A changed file, symlink replacement, truncation,
metadata mismatch, incompatible parser, corrupt JSON, oversized sidecar, or
partial publication falls back to ordinary parsing. A source change detected
while an index is being loaded or built aborts use or publication. Callers
should keep the PDF stable during indexed parsing and subsequent lookups.
Encrypted PDFs currently fall back to ordinary parsing because the persistent
index does not load encryption trailer state, and ``save_index()`` on an
encrypted document raises :class:`~pdfreader.exceptions.PersistentIndexError`.

The default content digest is deliberately complete rather than a sampled
fingerprint: an index must not return objects from a different PDF. The sidecar stores
trailer metadata, which may include PDF identifiers and therefore should be
kept with the same privacy controls as the application cache. It does not
store the source path or PDF stream bytes.

Publication and cleanup
-----------------------

PersistentIndex.save writes a temporary file in the destination directory,
flushes and syncs it, and publishes it with os.replace. Concurrent readers
therefore see either the previous complete index or the new complete index.
Readers do not lock or modify a published sidecar. Applications must reserve
the destination path in an application-owned directory, coordinate all writers
and cleanup calls, and set permissions so untrusted users or processes cannot
replace it. Applications also own the retention policy and explicit cleanup.
The trailing digest is an integrity check against accidental corruption, not
authentication. It is unkeyed, so anyone who can write the index directory can
produce a sidecar with a valid digest. Pdfreader still rejects a sidecar unless
its recorded PDF hash matches the file being opened and range-checks xref
offsets against the file size, but a forged sidecar for a matching PDF could
still steer object lookups to other offsets inside that file. With ``verify="fast"`` the recorded identity is the sampled hash and modification time, which a forger who can write the sidecar can also compute, so the protection against a forged sidecar is weaker still. Keep the index
directory writable only by the application.

After the application no longer needs the sidecar, it can remove it
explicitly::

  index.remove()

``remove()`` ignores a missing file. ``save()`` and ``remove()`` only replace
or delete a pdfreader sidecar (a file that starts with the sidecar's magic
bytes, damaged or not) or an empty file: any other existing file, including a
PDF whose header is not at the very start, makes them raise
``PersistentIndexError`` and is left alone. When a sidecar is replaced its
permission bits are kept; a new one is created readable and writable by the
owner only (mode ``0600``). A missing or unwritable directory, or any other
operating-system error while writing or removing, is reported as
``PersistentIndexError`` too, with the original ``OSError`` as its cause.
The directory itself is not flushed to disk on Windows, where it cannot be
opened.

Parameters, status and errors
-----------------------------

``PersistentIndex(path, verify="full")``
  ``path`` is a string or path-like object; ``verify`` is one of
  ``PersistentIndex.verify_modes`` (``"full"``, ``"content"``, ``"fast"``, see
  `Choosing a verification mode`_) and any other value raises ``ValueError``.
  Pass the instance to ``PDFDocument(source, index=index)`` or
  ``SimplePDFViewer(source, index=index)``. Anything but a ``PersistentIndex``
  raises ``TypeError``.

``index.last_load_status``
  ``"not_loaded"`` before any open, then ``"missing"`` (no sidecar file),
  ``"loaded"`` or ``"invalid"`` (the sidecar was rejected, for any of the
  reasons above, and the document was parsed normally).

``PDFDocument.save_index()``
  Publishes the sidecar. It raises ``ValueError`` when the document was
  opened with a different index, ``TypeError`` when the argument is not a
  :class:`~pdfreader.document.PersistentIndex`, and
  :class:`~pdfreader.exceptions.PersistentIndexError`
  when the PDF is encrypted, changed while the index was built, would be
  overwritten by the index path, or exceeds the size limits
  (``max_index_bytes`` 64 MiB, ``max_xref_sections`` 4096, ``max_xref_entries``
  and ``max_page_sources`` 2,000,000).
  :class:`~pdfreader.exceptions.IndexFormatError` is the subclass for malformed
  index data; ``load`` handles it internally, because an unusable sidecar is
  never an error for the caller.

Thread safety
  An index instance keeps per-open state (``last_load_status`` and the
  fingerprint of the last source it loaded), and documents are not thread-safe
  (:doc:`large-files`). Use one ``PersistentIndex`` per document opened in a
  thread. Different instances may point at the same sidecar path: readers never
  lock or modify it, and writers replace it atomically.

When it helps and when it does not
----------------------------------

In the default ``"full"`` and in ``"content"`` mode every indexed open computes
a SHA-256 over the complete PDF once, before the sidecar is read. For a source
with a file descriptor, a change during loading is detected by comparing the
file's size, inode, modification time and change time before and after instead
of hashing again; an in-memory source is hashed again. The cost of the hash
grows with file size. The index saves only xref parsing and page-tree
discovery.

* It can help when open time is dominated by xref parsing or a deep page tree,
  for example a PDF with many xref entries, and the file is opened many times.
* It will not help, and can be slower, when the PDF is small or when xref and
  page-tree work is already cheap, because the hashing and sidecar validation
  can cost as much as the parsing they replace.
* It does not speed up content-stream interpretation, text extraction, or image
  decoding.
* It does not help encrypted PDFs, which fall back to ordinary parsing.

Measure with your own files before adopting it. The repository's benchmark
reports the ratio of indexed to ordinary open time for five fixtures:

.. code-block:: console

   python benchmarks/repeat_open.py --repeat 15 --output repeat-open-results.json

Use ``--source file`` to open from a real file (required for ``verify="fast"``
to apply) and ``--verify`` to pick the mode. Absolute timings depend on the
machine and are not quoted here; the table in the next section gives ratios. The benchmark also reports index build and save cost and fails if
indexed output differs from ordinary parsing; timings are advisory.

Choosing a verification mode
----------------------------

``PersistentIndex(path, verify=...)`` selects how the sidecar is tied to the
PDF. Build and load with the same mode; a sidecar written by another mode is
ignored.

* ``"full"`` (default): SHA-256 of the whole file plus size, device, inode and
  modification time. Safest, but copying, restoring or touching the PDF makes
  the sidecar miss.
* ``"content"``: SHA-256 of the whole file and its size only. The same safety
  as ``"full"`` for the content, and the sidecar survives a copy, ``rsync`` or
  ``touch``. Cost still grows with file size.
* ``"fast"``: size, modification time and a SHA-256 of sampled blocks (the
  first and last 32 KiB and 32 evenly spaced 4 KiB blocks; the whole file when
  it is at most 256 KiB). Cost does not grow with file size. It cannot see an
  edit that keeps both the size and the modification time and touches no
  sampled block, for example a deliberate same-size patch followed by
  restoring the timestamp. Treat the sidecar like any other cache keyed by
  modification time. In-memory sources have no modification time and use
  ``"content"``.

The relative cost below is the median indexed open divided by the median
ordinary open (lower is better; above 1.0 the index is slower) from one local
run of ``python benchmarks/repeat_open.py --repeat 15 --source file --verify
<mode>``. Treat differences of about 0.05 as noise (re-measured on 2026-12-04; the
values agreed with the table within that margin).

.. list-table::
   :header-rows: 1

   * - Fixture
     - Size
     - ``full``
     - ``content``
     - ``fast``
   * - bundled form
     - 62 KB
     - 0.33
     - 0.32
     - 0.35
   * - bundled tutorial
     - 10 KB
     - 0.59
     - 0.58
     - 0.59
   * - generated deep page tree
     - 24 KB
     - 0.79
     - 0.78
     - 0.79
   * - generated xref-heavy
     - 870 KB
     - 0.97
     - 0.98
     - 0.97
   * - generated large stream
     - 2 MB
     - 4.7
     - 4.7
     - 2.0

Two conclusions follow. For small files the choice of mode does not matter and
the index pays off only where page-tree discovery is expensive. For a file whose
ordinary open is cheap (here a large stream that the open never reads) the
full-file hash dominates and the ratio grows with file size; ``"fast"`` removes
that growth but still does not beat ordinary parsing because loading and
validating the sidecar has its own fixed cost. Do not expect a gain when the
ordinary open is already fast, as for the xref-heavy fixture where decoding a
large index costs about as much as parsing the xref table.

Verify the round trip on a bundled sample. The first open finds no sidecar,
``save_index`` publishes one, and the next open loads it:

.. testsetup::

   import os, tempfile
   from pdfreader import PersistentIndex

.. doctest::

   >>> directory = tempfile.mkdtemp()
   >>> path = os.path.join(directory, "form.pdfreader-index")
   >>> source = os.path.join(samples_dir, "maple-hollow-registration-packet.pdf")
   >>> index = PersistentIndex(path)
   >>> with open(source, "rb") as stream:
   ...     document = PDFDocument(stream, index=index)
   ...     print(index.last_load_status, len(list(document.pages())))
   ...     document.save_index()
   missing 8
   >>> reader = PersistentIndex(path)
   >>> with open(source, "rb") as stream:
   ...     document = PDFDocument(stream, index=reader)
   ...     print(reader.last_load_status, len(list(document.pages())))
   loaded 8
   >>> with open(path, "wb") as sidecar:
   ...     unused = sidecar.write(b"PDFREADER-INDEX\x00truncated")
   >>> broken = PersistentIndex(path)
   >>> with open(source, "rb") as stream:
   ...     document = PDFDocument(stream, index=broken)
   ...     print(broken.last_load_status, len(list(document.pages())))
   invalid 8
   >>> broken.remove()
   >>> os.rmdir(directory)

A corrupt sidecar is ignored and the document parses normally.

See :doc:`large-files` for other ways to reduce memory and open cost.
