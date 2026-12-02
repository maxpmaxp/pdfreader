.. meta::
   :description: Read and inspect PDF files in Python with pdfreader. Start with installation, a quickstart, task-based examples, or the API reference.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: pdfreader: read and extract data from PDFs in Python
   :og:url: https://pdfreader.readthedocs.io/en/latest/
   :og:description: Parse PDF objects or extract decoded text, images, forms, fonts, and metadata with a read-only Python API.
   :og:site_name: pdfreader documentation
   :og:type: website

pdfreader |release| documentation
=================================

**pdfreader** is a read-only Python library for inspecting PDF files and
extracting their content. It targets the PDF 1.7 data model and recognizes PDF
2.0 file headers. See :doc:`pdf-compatibility` for the supported scope and
reporting guidance.

* :class:`~pdfreader.document.PDFDocument` gives low-level access to the
  document catalog, page tree, indirect objects, streams, and metadata.
* :class:`~pdfreader.viewer.SimplePDFViewer` interprets page content and writes
  decoded text, images, forms, and inline images to a
  :class:`~pdfreader.viewer.SimpleCanvas`.

Choose a starting point
-----------------------

:doc:`installation`
  Install or upgrade pdfreader and check supported Python versions.

:doc:`tutorial`
  Open a PDF, choose the right interface, and extract content in a few lines.

:doc:`examples/index`
  Follow task-oriented guides for text, images, forms, fonts, CMaps, and raw
  objects.

:doc:`api/index`
  Look up public classes, methods, attributes, and PDF object types.

:doc:`pdf-compatibility`
  Understand PDF 1.7 and PDF 2.0 compatibility boundaries.

:doc:`large-files`
  Bound retained objects and rendered pages in long-running workloads.

Capabilities and limits
-----------------------

pdfreader can:

* decode text strings and preserve content-stream text operators;
* extract image XObjects, inline images, image masks, and form XObjects;
* inspect fonts, CMaps, annotations, metadata, and other PDF objects;
* open encrypted or password-protected documents when given the password; and
* read objects lazily instead of loading the complete file up front.

pdfreader does not create, edit, split, merge, or convert PDF files. Extracted
strings follow PDF content-stream order; they are not automatically arranged
into visual lines, columns, or tables. See :doc:`examples/document_vs_viewer`
before choosing an interface.

Get help and contribute
-----------------------

Use the `GitHub issue tracker <https://github.com/maxpmaxp/pdfreader/issues>`_
for bug reports, questions, and feature requests. Contributions may include
code, tests, reviews, bug reports, or documentation improvements. The
`project source <https://github.com/maxpmaxp/pdfreader>`_ is available on
GitHub.

Build this documentation
------------------------

The documentation source is in the ``doc/`` directory. From a source checkout
with the documentation dependencies installed, build the HTML site with::

  python -m sphinx -E -b html doc doc/_build/html

Table of contents
-----------------

.. toctree::
   :maxdepth: 3

   installation
   tutorial
   large-files
   pdf-compatibility
   examples/index
   api/index
