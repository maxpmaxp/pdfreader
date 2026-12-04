.. meta::
   :description: Save and reuse a read-only sidecar index to speed up repeated opens of the same large PDF with pdfreader. Covers validation, invalidation, and safety.
   :og:title: Persistent indexes for repeated PDF opens in pdfreader
   :og:description: Opt in to a versioned, pickle-free sidecar index that skips xref and page-tree scanning when the same PDF is opened again.
   :og:site_name: pdfreader documentation
   :og:type: article

Persistent indexes for repeated opens
=====================================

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
Because the digest is unkeyed, it detects corruption but does not authenticate
stored lookup data.

After the application no longer needs the sidecar, it can remove it
explicitly::

  index.remove()

Performance evidence
--------------------

Repeat-open profiling on macOS arm64 with CPython 3.10.9 found the largest
repeated initialization cost in the deterministic 869 KiB, 20,001-entry xref
fixture at about 20.4 ms median. A 48-level page tree took about 38.7 ms for
full page enumeration after warm-up. The bundled tutorial and form PDFs were
about 1.5 ms and 3.3 ms for initialization, respectively. The narrow index
therefore targets xref parsing and completed page-tree discovery; timing is
workload-dependent.

Run the reproducible comparison locally with::

  python benchmarks/repeat_open.py --repeat 5 \
      --output repeat-open-results.json

The benchmark reports first-open and indexed repeated-open medians, individual
samples, index construction cost, and a semantic digest over the checked
outputs and representative xref lookups. It is advisory for timing and fails
if indexed output differs from ordinary parsing.
