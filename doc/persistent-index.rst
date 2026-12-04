.. meta::
   :description: Opt-in sidecar index for repeated opens of one PDF in pdfreader: when it helps, when the full-file hash makes it no faster, plus validation and safety.
   :og:title: Persistent indexes for repeated PDF opens in pdfreader
   :og:description: Opt in to a versioned, pickle-free sidecar index that skips xref and page-tree scanning when the same PDF is opened again.
   :og:site_name: pdfreader documentation
   :og:type: article

Persistent indexes for repeated opens
=====================================

A persistent index is an opt-in sidecar file that stores a PDF's xref locations
and page locations so a later open can skip xref parsing and page-tree
discovery. It does not help every workload: every indexed open still reads the
whole PDF to compute a SHA-256 digest. See `When it helps and when it does not`_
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
sidecar integrity digest, device and inode when available, byte size,
nanosecond modification time when available, and a SHA-256 digest of the
complete PDF contents. A changed file, symlink replacement, truncation,
metadata mismatch, incompatible parser, corrupt JSON, oversized sidecar, or
partial publication falls back to ordinary parsing. A source change detected
while an index is being loaded or built aborts use or publication. Callers
should keep the PDF stable during indexed parsing and subsequent lookups.
Encrypted PDFs currently fall back to ordinary parsing because the persistent
index does not load encryption trailer state.

The content digest is deliberately complete rather than a sampled fingerprint:
an index must not return objects from a different PDF. The sidecar stores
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
still steer object lookups to other offsets inside that file. Keep the index
directory writable only by the application.

After the application no longer needs the sidecar, it can remove it
explicitly::

  index.remove()

When it helps and when it does not
----------------------------------

Every indexed open computes a SHA-256 over the complete PDF, twice: once before
the sidecar is read and once after it is validated, to detect a file that
changed during loading. The cost of that hashing grows with file size. The
index saves only xref parsing and page-tree discovery.

* It can help when open time is dominated by xref parsing or a deep page tree,
  for example a PDF with many xref entries, and the file is opened many times.
* It will not help, and can be slower, when the PDF is small or when xref and
  page-tree work is already cheap, because the hashing and sidecar validation
  can cost as much as the parsing they replace.
* It does not speed up content-stream interpretation, text extraction, or image
  decoding.
* It does not help encrypted PDFs, which fall back to ordinary parsing.

Measure with your own files before adopting it. The repository's benchmark
reports the ratio of indexed to ordinary open time for four fixtures:

.. code-block:: console

   python benchmarks/repeat_open.py --repeat 15 --output repeat-open-results.json

Two local runs of that command produced indexed/ordinary median ratios between
roughly 0.5 and 1.0 for the bundled form and tutorial PDFs and the generated
xref-heavy and deep-page-tree fixtures, with the larger fixtures close to 1.0
(no gain beyond noise). Absolute timings depend on the machine and are not
quoted here. The benchmark also reports index build and save cost and fails if
indexed output differs from ordinary parsing; timings are advisory.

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
   ...     unused = sidecar.write(b"not an index")
   >>> broken = PersistentIndex(path)
   >>> with open(source, "rb") as stream:
   ...     document = PDFDocument(stream, index=broken)
   ...     print(broken.last_load_status, len(list(document.pages())))
   invalid 8
   >>> broken.remove()
   >>> os.rmdir(directory)

A corrupt sidecar is ignored and the document parses normally.

See :doc:`large-files` for other ways to reduce memory and open cost.
