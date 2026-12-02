.. meta::
   :description: Use the pdfreader command-line interface to inspect PDF metadata, text, images, annotations, diagnostics, and cache statistics.
   :og:title: Inspect PDFs with the pdfreader command-line interface
   :og:description: Read PDFs from files or standard input and produce stable human-readable or versioned JSON reports.
   :og:site_name: pdfreader
   :og:type: article

Inspect PDFs from the command line
===================================

The ``pdfreader`` command and ``python -m pdfreader`` expose the same
read-only report. The command uses the existing :class:`~pdfreader.viewer.SimplePDFViewer`
API; it does not rasterize pages or invoke another PDF engine.

Basic usage
-----------

Read a file and print a human-readable report::

  pdfreader document.pdf

The report includes the PDF version, page count, document metadata, decoded
text, image descriptors, and annotations for each selected page. Select pages
with one-based numbers and inclusive ranges::

  python -m pdfreader --pages 1,3-4 document.pdf

The default input is standard input. The report can be written to a file with
``--output``::

  cat document.pdf | pdfreader --json --output report.json -

JSON contract
-------------

Pass ``--json`` to select the versioned JSON format. Every JSON report has
these top-level keys:

``schema``
  Always ``"pdfreader.cli"``.
``schema_version``
  The integer version of this report contract. It is currently ``1``.
``input``
  Contains only ``kind`` (``"file"`` or ``"stdin"``); local paths are not
  copied into the report.
``document``
  Contains ``pdf_version``, the complete ``page_count``, and ``metadata``.
``selected_pages``
  The one-based page numbers included in ``pages``.
``pages``
  Page objects with ``number``, decoded ``text``, ``strings``,
  ``grouped_strings``, ``images``, ``inline_images``, ``forms``, and
  ``annotations``. The page ``text`` includes text from each stored Form
  XObject once; form-local image names remain nested under ``forms``.
``diagnostics``
  ``null`` unless ``--diagnostics`` is used; otherwise a list of the public
  unresolved-glyph diagnostic records.
``cache_statistics``
  ``null`` unless ``--cache-stats`` is used; otherwise the public viewer cache
  statistics.

Image entries contain dimensions, PDF image properties, encoded byte length,
and a SHA-256 digest. They never contain the encoded or decoded image bytes.
Annotation entries contain the subtype, rectangle, and safe action summaries;
link URIs are included when the PDF supplies a valid UTF-8 URI. Metadata and
other binary values are represented by their length and SHA-256 digest.

The JSON key set and meanings are stable within a ``schema_version``. A
future incompatible report shape will use a new integer version.

Diagnostics and cache statistics
--------------------------------

Unresolved glyph records are collected only when requested, so ordinary text
extraction keeps the library's default behavior and cost::

  pdfreader --diagnostics --json document.pdf

Cache counters are available from the existing viewer cache API::

  pdfreader --cache-stats --json document.pdf

Errors and output
-----------------

Malformed input, an unreadable file, an invalid page selection, an output
write failure, or an attempt to replace the input PDF produces a short
actionable message on standard error and a nonzero exit status. Error messages
do not echo passwords, local paths, or raw PDF content. ``--output -``
explicitly selects standard output.
