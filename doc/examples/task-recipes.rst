.. meta::
   :description: Task-oriented pdfreader recipes for invoices, key-value text, forms, annotations, images, fonts, glyph diagnostics, large files, encryption, and malformed PDFs.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: pdfreader task-oriented extraction recipes
   :og:description: Choose current pdfreader APIs for common extraction tasks and understand their output semantics, limitations, and failure modes.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  import os.path
  from pdfreader import PDFDocument, SimplePDFViewer
  text_file_name = os.path.join(samples_dir, 'example-text-service-desk.pdf')
  annotation_file_name = os.path.join(samples_dir, 'annotated-garden-notice.pdf')
  encrypted_file_name = os.path.join(samples_dir, 'encrypted-board-memo.pdf')


Task-oriented PDF extraction recipes
====================================

These recipes start from the public 0.2.0 API and keep the result close to the
PDF data model. Use :class:`~pdfreader.document.PDFDocument` for raw objects,
page resources, and streams. Use :class:`~pdfreader.viewer.SimplePDFViewer`
when page-content operators should be interpreted into a
:class:`~pdfreader.viewer.SimpleCanvas`.

Every input below is opened in binary mode. Keep the seekable stream open while
the document or viewer is in use; the parser may seek again during object,
page, or stream lookup. ``SimplePDFViewer.render()`` interprets the current
page's content stream. It does not rasterize a complete page, infer visual
layout, run OCR, or edit the source PDF.

The doctests use repository-owned samples that can also be downloaded from the
individual example pages: :download:`text sample <pdfs/example-text-service-desk.pdf>`,
:download:`annotation sample <pdfs/annotated-garden-notice.pdf>`, and
:download:`encrypted sample <pdfs/encrypted-board-memo.pdf>`.


Extract invoice or key-value text
---------------------------------

For a machine-generated invoice or form with stable labels, begin with decoded
content-stream fragments. ``strings`` is the smallest representation;
``grouped_strings`` keeps each text-showing operation together; and
``text_content`` includes the decoded strings alongside PDF operators. None of
these values is a line-oriented or coordinate-oriented document model.

.. doctest::

  >>> with open(text_file_name, "rb") as stream:
  ...     viewer = SimplePDFViewer(stream)
  ...     viewer.render()
  >>> "Weekly Service Desk Summary" in viewer.canvas.grouped_strings
  True
  >>> "WK-2031-07" in viewer.canvas.strings
  True

A label-aware application parser can inspect grouped fragments and define its
own field contract. The helper below handles a value in the same fragment as a
label or in the following fragment; an invoice-specific parser should add its
own separators, validation, and ambiguity handling.

.. code-block:: python

  def value_after_label(fragments, label):
      for index, fragment in enumerate(fragments):
          if label not in fragment:
              continue
          remainder = fragment.split(label, 1)[1].strip(" :#\t")
          if remainder:
              return remainder
          if index + 1 < len(fragments):
              return fragments[index + 1].strip()
          break
      raise LookupError("label not found or has no following value: {}".format(label))


  with open("invoice.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      viewer.render()
      fragments = viewer.canvas.grouped_strings
      invoice_number = value_after_label(fragments, "Invoice number")
      total = value_after_label(fragments, "Total")

Output is in PDF content-stream order. A value may be split across several
fragments, a label may be absent, and repeated labels are ambiguous unless the
application adds a rule. Check the extracted values against the source
document's expected fields; a successful parse is not proof that an invoice
was interpreted correctly. If the label is only visible in a raw content
stream, inspect ``canvas.text_content`` as in :doc:`extract_page_text`.


Handle tables and multi-column text
-----------------------------------

Read a table or newspaper-style page as fragments first, and decide whether
content-stream order is useful for the application:

.. code-block:: python

  with open("report.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      viewer.render()
      fragments = viewer.canvas.grouped_strings
      page_text = "".join(viewer.canvas.strings)

``grouped_strings`` groups text by ``Tj`` or ``TJ`` operation. Numeric
positioning adjustments in a ``TJ`` array do not create spaces or rows, and
the viewer does not expose a reconstructed reading order. Columns can be
interleaved, table cells can be split into several fragments, and text inside a
form can be stored separately from top-level page text.

Do not split on whitespace and treat the result as table rows without testing
the target PDFs. Coordinate-aware table extraction, visual reading order,
column detection, and complete-page rasterization require application-specific
logic or another tool. See :doc:`extract_page_text` for the available text
representations and :doc:`../comparison` for capability trade-offs.


Read form text and annotations
------------------------------

Form XObjects are reusable content streams. When a page invokes one,
``SimplePDFViewer`` stores the directly rendered form under
``canvas.forms``. Each value is another ``SimpleCanvas``. A small recursive
helper can collect decoded form text when appending form text after page text
is acceptable:

.. code-block:: python

  def text_from_canvas(canvas):
      fragments = list(canvas.strings)
      for form_canvas in canvas.forms.values():
          fragments.extend(text_from_canvas(form_canvas))
      return "".join(fragments)


  with open("form.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      viewer.render()
      text = text_from_canvas(viewer.canvas)

The output is decoded text, not an invocation-complete or position-preserving
transcript. A form resource is represented once by name, so a form invoked
more than once is not repeated by this helper. The current viewer also does
not recursively render nested form ``Do`` operations. See
:doc:`extract_form_text` for a repository-owned form fixture and the full
behavioral example.

Annotations are page objects, not decoded page text. The current page exposes
its raw annotation array through ``viewer.canvas.annotations``; a page without
annotations exposes ``None``. The compatibility alias ``viewer.annotations``
is deprecated in the 0.2.x series.

.. doctest::

  >>> with open(annotation_file_name, "rb") as stream:
  ...     viewer = SimplePDFViewer(stream)
  ...     viewer.render()
  ...     len(viewer.canvas.annotations)
  3
  >>> with open(annotation_file_name, "rb") as stream:
  ...     viewer = SimplePDFViewer(stream)
  ...     viewer.render()
  ...     links = []
  ...     for annotation in viewer.canvas.annotations:
  ...         if annotation.Subtype != 'Link':
  ...             continue
  ...         action = annotation.A
  ...         if action is not None and action.URI is not None:
  ...             links.append(action.URI)
  ...     links
  [b'http://www.example.org/marrowfield', b'http://example.com', b'mailto:plots@example.org']

Annotation dictionaries and values remain PDF objects; URIs can be byte
strings, and not every annotation has an ``A.URI`` entry. pdfreader does not
follow, edit, or render annotation appearances. See the annotation section in
:doc:`../tutorial` for the object model and PDF specification link.


Extract images from a page
--------------------------

After interpreting a page, image XObjects are in ``canvas.images`` and inline
images from ``BI``/``ID``/``EI`` operators are in ``canvas.inline_images``.
Supported image objects can be converted to Pillow images:

.. code-block:: python

  with open("page-with-images.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      viewer.render()
      for image in viewer.canvas.images.values():
          pillow_image = image.to_Pillow()
          try:
              consume_image(pillow_image)
          finally:
              pillow_image.close()

  # Inline images are a list rather than a name-to-object mapping.
  for image in viewer.canvas.inline_images:
      pillow_image = image.to_Pillow()
      pillow_image.close()

``to_Pillow()`` returns an image object; it does not place the image at its
page coordinates or compose a page. Masks are image objects too and may need
different application handling. The top-level ``images`` collection contains
images reached by the page's ``Do`` operations. Image XObjects referenced only
inside a form are not recursively collected by the current form viewer, and
unsupported or malformed image filters can fail during conversion. See
:doc:`extract_image` for image XObjects, inline images, masks, and the
repository-owned image fixtures.


Inspect fonts and CMaps
-----------------------

When a text result is surprising, inspect the page's font resources with
``PDFDocument`` before guessing at character mappings:

.. code-block:: python

  from pdfreader import PDFDocument
  from pdfreader.viewer.resources import Resources

  with open("document.pdf", "rb") as stream:
      document = PDFDocument(stream)
      page = document.page(1)
      resources = Resources.from_page(page)
      for resource_name, font in resources.Font.items():
          print(
              resource_name,
              font.Subtype,
              getattr(font, "BaseFont", None),
              bool(getattr(font, "ToUnicode", None)),
          )

If a font has a ``ToUnicode`` stream, its decoded bytes are available through
``font.ToUnicode.filtered``. Embedded font data can be reached through the
font descriptor. These are inspection paths, not a promise that every PDF
font can be reconstructed or that a font name identifies a Unicode code point.
Continue with :doc:`extract_fonts` and :doc:`extract_cmap` for focused
examples.


Diagnose unknown glyphs
-----------------------

Enable structured diagnostics when reliable PDF mappings do not explain a
missing or incorrect character. Diagnostics are disabled by default and do
not change the historical text output when collection is enabled:

.. code-block:: python

  from pdfreader import SimplePDFViewer

  with open("document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(
          stream,
          collect_glyph_diagnostics=True,
      )
      for canvas in viewer:
          consume_text(canvas.strings)

      for diagnostic in viewer.glyph_diagnostics:
          print(
              diagnostic.font_key,
              diagnostic.code_hex,
              diagnostic.count,
              diagnostic.page_numbers,
          )

Records aggregate repeated occurrences and keep bounded resource-name and page
context. ``font_key`` is stable only within the current document; ``code_hex``
identifies the original source bytes. The diagnostic does not infer the
intended Unicode character. For a document-local mapping, return a string from
a ``glyph_resolver`` keyed by ``info.font_key`` and ``info.raw_code`` or
``info.code_hex``. Do not apply one global numeric offset to all fonts.

For strict pipelines, ``unknown_glyph_policy="raise"`` raises
:class:`~pdfreader.UnknownGlyphError` at the first unresolved code;
``replace`` emits the configured replacement and ``escape`` emits raw-byte
escapes. A resolver or policy is opt-in and does not repair layout. See
:doc:`../text-extraction` for the complete policy and resolver contract.


Process large files without retaining every page
-------------------------------------------------

Use a file-backed stream, process one canvas at a time, and write or consume
results before advancing. The iterator yields a copied canvas for each page;
do not append every canvas to a list when the output can be streamed.

.. code-block:: python

  from pdfreader import CacheLimits, SimplePDFViewer

  limits = CacheLimits(
      resolved_objects=512,
      registry_objects=1024,
      decoders=128,
      cmaps=128,
      pages=2,
      canvases=2,
  )

  with open("large-document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream, cache_limits=limits)
      for page_number, canvas in enumerate(viewer, 1):
          write_page_text(page_number, "".join(canvas.strings))

``CacheLimits`` counts entries, not bytes. Evicted objects, pages, decoders,
CMaps, and canvases may be parsed again, and image buffers or application-owned
output are not covered by these limits. The default is unlimited for backward
compatibility. Inspect ``viewer.cache_statistics`` and call
``viewer.clear_caches()`` when a long-running process needs to release cached
values deliberately. See :doc:`../large-files` for tuning guidance.


Select only specific pages
--------------------------

For a small set of pages, navigate directly instead of iterating through the
whole document:

.. code-block:: python

  from pdfreader import SimplePDFViewer

  with open("large-document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      for page_number in (1, 25, 100):
          viewer.navigate(page_number)  # page numbers are one-based
          viewer.render()
          save_result(page_number, "".join(viewer.canvas.strings))

The result is still content-stream order for each selected page. An invalid
page raises ``PageDoesNotExist`` during navigation, and a page can contain no
decoded strings even when it visibly contains text. Retaining output strings
or converted images is the application's memory decision; cache limits do not
make that output bounded.


Open encrypted PDFs
-------------------

Pass the password to either ``PDFDocument`` or ``SimplePDFViewer``. This
repository-owned fixture uses ``qwerty``:

.. doctest::

  >>> with open(encrypted_file_name, "rb") as stream:
  ...     viewer = SimplePDFViewer(stream, password="qwerty")
  ...     viewer.render()
  ...     bool(viewer.canvas.strings)
  True

An incorrect password fails during construction:

.. doctest::

  >>> with open(encrypted_file_name, "rb") as stream:
  ...     SimplePDFViewer(stream, password="wrong password")
  Traceback (most recent call last):
  ...
  pdfreader.exceptions.InvalidPasswordError: The PDF password is incorrect or access is not permitted.

Output is decrypted PDF content exposed through the same object and canvas
APIs; it is not a new unencrypted PDF. The current implementation supports the
PDF ``Standard`` security handler and raises
``InvalidPasswordError`` for an incorrect password or
``UnsupportedEncryptionError`` for an unsupported encryption handler. Both
remain ``ValueError`` subclasses for compatibility. Do not log passwords or
treat a successful construction as authorization for content outside the
application's scope. See :doc:`../tutorial` for the supported encrypted
fixture and empty password behavior.


Troubleshoot malformed or scanned PDFs
--------------------------------------

Separate structure failures from page-content failures. First construct a
``PDFDocument`` and inspect its header or page tree; then navigate and
interpret one page at a time. Catch
:class:`~pdfreader.exceptions.PDFException` for failures caused by PDF input,
and retain the built-in compatibility catches for older parser paths or
application-level input validation:

.. code-block:: python

  from pdfreader import PDFDocument, SimplePDFViewer
  from pdfreader.exceptions import PDFException

  try:
      with open("suspect.pdf", "rb") as stream:
          document = PDFDocument(stream)
          print(document.header.version)
          print(document.page_tree_statistics)
          viewer = SimplePDFViewer(stream)
          viewer.navigate(1)
          viewer.render()
          print(viewer.canvas.strings)
  except (PDFException, AttributeError, KeyError, TypeError, ValueError) as error:
      print("Could not read PDF: {}".format(error))

Best-effort object lookup is not repair, validation, sanitization, or a
guarantee that every page is usable. Keep the original bytes and the failed
operation when reporting a malformed-input problem. See
:doc:`../malformed-pdfs` for the parser's supported recovery boundaries.

For a scanned or image-only page, an empty ``canvas.strings`` means that the
current content interpretation produced no decoded text; it does not invoke
OCR. Check ``canvas.images`` and ``canvas.inline_images`` for top-level image
objects, and inspect ``canvas.forms`` as well. An image XObject invoked inside
a form is not added to the current form canvas's image collection by the
current viewer, so empty top-level collections are not proof that the PDF has
no embedded image. Use :class:`~pdfreader.document.PDFDocument` with
``Resources.from_page(page)`` and the form resource dictionaries when that
distinction matters; :doc:`../images` shows the raw-resource path.

pdfreader can expose supported image objects and convert them to Pillow images,
but it does not rasterize a composed page, deskew it, or recognize text. A
separate renderer/OCR pipeline is required, with its dependencies and failure
handling kept explicit. See :doc:`extract_image` and
:doc:`integration-recipes` for the image boundary and an optional
application-level OCR integration.

If the page contains text but characters are missing, use the unknown-glyph
diagnostics recipe above instead of assuming that the page is a scan.


Choose the next detailed guide
------------------------------

* :doc:`document_vs_viewer` explains the raw-object versus page-content split.
* :doc:`extract_page_text` compares ``strings``, ``grouped_strings``, and
  ``text_content``.
* :doc:`extract_form_text`, :doc:`extract_image`, :doc:`extract_fonts`, and
  :doc:`extract_cmap` provide repository-owned fixtures for focused tasks.
* :doc:`../text-extraction`, :doc:`../large-files`, and
  :doc:`../malformed-pdfs` cover diagnostics, memory, and parser failures in
  more depth.
