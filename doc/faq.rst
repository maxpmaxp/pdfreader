.. meta::
   :description: Answers to common pdfreader questions: scanned PDFs, text order, passwords, large files and memory, garbled or missing characters, and supported Python versions.
   :og:title: pdfreader FAQ: common questions about extracting PDF text in Python
   :og:description: Short answers with links for scanned PDFs, reading order, encrypted files, memory use, and unknown glyphs.
   :og:site_name: pdfreader documentation
   :og:type: article

Frequently asked questions
==========================

Short answers to the questions that come up most often. Each answer links to
the guide with working examples.

Can pdfreader extract text from a scanned PDF?
----------------------------------------------

Only if the PDF contains a text layer. pdfreader decodes text that is encoded
in the file; it does not perform OCR. For image-only pages, extract the page
images (see :doc:`images`) and send them to an OCR engine. The OCR fallback
pattern is in :doc:`examples/integration-recipes`.

Why is extracted text not in visual reading order?
--------------------------------------------------

pdfreader returns text in PDF content-stream order, which is the order the
producing application wrote it. Multi-column layouts, tables, and headers can
therefore appear interleaved. pdfreader does not reconstruct lines, columns, or
tables. See :doc:`examples/document_vs_viewer` and :doc:`comparison` if you need
layout-aware extraction.

How do I open a password-protected PDF?
---------------------------------------

Pass the password when you create the document or viewer. Documents that use a
supported PDF standard security handler can then be read. The
:doc:`tutorial` shows a complete example.

My text is garbled or characters are missing. What now?
-------------------------------------------------------

The font probably lacks a Unicode mapping for some glyph codes. Collect
structured unknown-glyph diagnostics, then either supply a document-local glyph
resolver or choose an explicit unknown-glyph policy. The steps are in
:doc:`text-extraction`. From the command line, add ``--diagnostics`` (see
:doc:`cli`).

How do I process very large PDFs without running out of memory?
---------------------------------------------------------------

Combine three opt-in tools: bounded caches
(:class:`~pdfreader.CacheLimits`, see :doc:`large-files`), page-at-a-time
streaming that releases each page after you consume it (:doc:`streaming`), and
an optional sidecar index that speeds up repeated opens
(:doc:`persistent-index`).

Should I use PDFDocument or SimplePDFViewer?
--------------------------------------------

Use :class:`~pdfreader.document.PDFDocument` for low-level access to the
catalog, page tree, indirect objects, streams, and metadata. Use
:class:`~pdfreader.viewer.SimplePDFViewer` when you want decoded page content:
text, images, forms, and annotations. :doc:`examples/document_vs_viewer`
compares them with examples.

Can I use pdfreader from the command line or in a pipeline?
-----------------------------------------------------------

Yes. The ``pdfreader`` command (also ``python -m pdfreader``) writes
human-readable or versioned JSON reports and can read a PDF from standard
input. See :doc:`cli` for the JSON contract and exit behavior.

What should I do with a PDF that fails to parse?
------------------------------------------------

Catch :class:`~pdfreader.exceptions.PDFException` (the base of the public
hierarchy) and read its structured context fields instead of parsing message
text. :doc:`malformed-pdfs` explains how to decide whether to preserve, reject,
or route the file elsewhere.

Which Python versions are supported?
------------------------------------

pdfreader is tested on Python 3.6 through Python 3.14 and does not support
Python 2. See :doc:`installation`.

Does pdfreader edit, merge, or render PDFs?
-------------------------------------------

No. It is a read-only parser and extractor. It does not create, edit, split,
merge, rasterize, or convert PDF files.

Where do I report a bug or ask a question?
------------------------------------------

Open an issue on `GitHub <https://github.com/maxpmaxp/pdfreader/issues>`_. When
you report a parsing problem, include a minimal non-confidential PDF that
reproduces it and the pdfreader and Python versions. See
:doc:`pdf-compatibility` for reporting guidance.
