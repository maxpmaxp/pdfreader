.. meta::
   :description: Read PDF trailer metadata, parsed dates, and raw catalog metadata streams with pdfreader.
   :og:title: Read PDF metadata with pdfreader
   :og:description: Inspect the trailer Info dictionary through PDFDocument or SimplePDFViewer and access raw catalog metadata streams when present.
   :og:site_name: pdfreader documentation
   :og:type: article

Read PDF metadata with pdfreader
================================

:attr:`~pdfreader.document.PDFDocument.metadata` reads the document's trailer
Info dictionary. It returns a dictionary or ``None`` when the file has no Info
entry. Values stored as PDF byte strings are decoded when possible, and
``CreationDate`` and ``ModDate`` are converted to
:class:`datetime.datetime` values when they match the parser's full PDF date
format. Shortened or otherwise unrecognized date strings remain strings.

Read the Info dictionary
------------------------

Keep the binary file open while the document is in use:

.. code-block:: python

  from pdfreader import PDFDocument

  with open("document.pdf", "rb") as stream:
      document = PDFDocument(stream)
      info = document.metadata or {}

      for key, value in sorted(info.items()):
          print("{}: {}".format(key, value))

The keys depend on the source PDF. Common entries include ``Title``,
``Author``, ``Subject``, ``Creator``, ``Producer``, ``CreationDate``, and
``ModDate``. Do not assume that any particular key exists or that an invalid
value can be decoded; an unrecognizable byte value remains a byte string.

The viewer exposes the same document-level metadata through
:attr:`~pdfreader.viewer.SimplePDFViewer.metadata`:

.. code-block:: python

  from pdfreader import SimplePDFViewer

  with open("document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      print(viewer.metadata)

Access a raw catalog metadata stream
-------------------------------------

The ``metadata`` property is not an XMP parser. If the catalog contains a
metadata stream, inspect its PDF object separately:

.. code-block:: python

  from pdfreader import PDFDocument

  with open("document.pdf", "rb") as stream:
      document = PDFDocument(stream)
      metadata_stream = document.root.Metadata
      if metadata_stream is not None:
          raw_xmp = metadata_stream.filtered
          print(raw_xmp[:100])

``filtered`` is the decoded stream bytes. Parsing XML, reconciling XMP with
the trailer Info dictionary, and interpreting application-specific fields are
application responsibilities.

Read-only boundary
------------------

pdfreader does not write, normalize, or remove metadata. It also does not
claim that the Info dictionary and a catalog metadata stream are consistent.
Use a PDF writer when metadata must be changed, and preserve the original
values when auditability matters.

For catalog, page-tree, and stream access, see :doc:`api/document`. For a
comparison with PDF libraries that can modify documents, see :doc:`comparison`.
