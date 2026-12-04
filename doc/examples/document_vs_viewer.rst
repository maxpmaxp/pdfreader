.. meta::
   :description: PDFDocument or SimplePDFViewer? How to choose between raw PDF objects and decoded page content in pdfreader, with a task-to-API decision table.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: PDFDocument or SimplePDFViewer: choose the right API
   :og:description: Understand how pdfreader document navigation, page rendering, canvases, and extracted data fit together.
   :og:site_name: pdfreader documentation
   :og:type: article

Should I use PDFDocument or SimplePDFViewer?
============================================

pdfreader separates file structure from page-content interpretation. Both
interfaces are read-only, but they answer different questions. In short: use
``SimplePDFViewer`` to get text and images from pages, and ``PDFDocument`` to
inspect the objects inside the file.

.. doctest::

  >>> import os.path
  >>> from pdfreader import PDFDocument, SimplePDFViewer
  >>> path = os.path.join(samples_dir, "example-text-service-desk.pdf")
  >>> with open(path, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)    # page content: text, images
  ...     viewer.render()
  ...     "".join(viewer.canvas.strings)[:25]
  'Weekly Service Desk Summa'
  >>> with open(path, "rb") as fd:
  ...     document = PDFDocument(fd)      # structure: catalog, fonts, streams
  ...     document.root.Type
  'Catalog'

Use PDFDocument for structure
-----------------------------

:class:`~pdfreader.document.PDFDocument` parses the PDF file structure. Use it
when you need to:

* traverse the catalog, page tree, or indirect references;
* inspect object numbers, generations, dictionaries, arrays, or raw streams;
* access resources such as fonts, CMaps, annotations, and metadata; or
* read content streams without interpreting their drawing and text operators.

PDFDocument resolves objects lazily and is the navigation engine used by the
viewer. It does not maintain graphics state or produce a canvas.

Use SimplePDFViewer for page content
------------------------------------

:class:`~pdfreader.viewer.SimplePDFViewer` builds on PDFDocument. Use it when
you need to decode and interpret the content displayed on a page:

* call :meth:`~pdfreader.viewer.SimplePDFViewer.navigate` to select a page;
* call :meth:`~pdfreader.viewer.SimplePDFViewer.render` to interpret its
  content operators; and
* read the resulting :class:`~pdfreader.viewer.SimpleCanvas` from
  :attr:`~pdfreader.viewer.SimplePDFViewer.canvas`.

The canvas stores decoded string fragments, text-showing groups, content-stream
text, image XObjects, inline images, and nested canvases rendered from form
XObjects. Navigation resets the current canvas, so call
:meth:`~pdfreader.viewer.SimpleCanvas.copy` before moving if you need to retain
its data. Viewer iteration returns canvas copies.

Decision guide
--------------

===============================  ===========================================
Task                             Start with
===============================  ===========================================
Read metadata or annotations     ``PDFDocument`` or viewer properties
Inspect arbitrary PDF objects    ``PDFDocument``
Locate a raw stream              ``PDFDocument``
Extract decoded page text        ``SimplePDFViewer`` and ``SimpleCanvas``
Extract displayed images/forms   ``SimplePDFViewer`` and ``SimpleCanvas``
Reconstruct visual layout        Canvas data plus application-specific logic
===============================  ===========================================

Both classes accept the same ``password`` argument for encrypted files. Both
read from a binary file object, so open files with ``"rb"`` and keep them
open while you use the object.

For missing Unicode mappings, continue with :doc:`../text-extraction`. For
large files or long-running services, see :doc:`../large-files`. Otherwise,
choose a task from :doc:`index` or open the :doc:`../api/index`.
