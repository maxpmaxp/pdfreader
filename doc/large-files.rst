.. meta::
   :description: Configure bounded pdfreader caches for large PDFs and long-running Python services without changing extracted content.

Large files and bounded caches
==============================

pdfreader resolves PDF objects lazily, but its historical default keeps every
resolved object, visited page, parsed font decoder, CMap, and rendered canvas
available for reuse. That remains the default for backward compatibility and
is usually fastest when a document is revisited frequently.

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
file-offset metadata when needed. Eviction can add parsing work but must not
change extracted strings, images, forms, annotations, or other PDF values.

Choose limits
-------------

Set only the limits relevant to the workload. Unspecified fields remain
unlimited. In particular, canvases containing images can be much larger than
text-only canvases, so a small ``canvases`` limit is useful for sequential
rendering. ``pages`` bounds page wrappers, while ``resolved_objects`` and
``registry_objects`` bound lower-level document values.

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
values explicitly. Clearing a viewer keeps its current page usable and clears
rendered canvases and decoder state. Lookup indexes remain available, so a
later access does not restart a brute-force scan.

Compatibility
-------------

``CacheLimits()`` leaves every limit as ``None`` and preserves the historical
unlimited behavior. Bounded mode is opt-in. It changes retention and may cause
an evicted object to be represented by a new Python wrapper when revisited;
the decoded PDF value and extracted output remain unchanged.
