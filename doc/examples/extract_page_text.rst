.. meta::
   :description: How to extract text from a PDF page in Python with pdfreader: decoded strings, grouped text operations, and content-stream text, with tested examples.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: How to extract text from a PDF page in Python
   :og:description: Compare decoded string fragments, grouped text operations, and content-stream text.
   :og:site_name: pdfreader documentation
   :og:type: article


.. testsetup::

  from pdfreader import SimplePDFViewer
  import os.path
  file_name = os.path.join(samples_dir, 'example-text-service-desk.pdf')

.. _examples-parse-texts:

How to extract text from a PDF page in Python
=============================================

The shortest answer is to render the page and join the decoded strings:

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> with open(file_name, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)
  ...     viewer.render()
  ...     text = "".join(viewer.canvas.strings)
  >>> text[:25]
  'Weekly Service Desk Summa'

``strings`` keeps content-stream order and PDF producers often split words
into several fragments, so join with ``""`` and expect to add your own
separators. The output is not in visual reading order; see
:doc:`../faq`.

The tutorial introduces :ref:`tutorial-texts`. This guide compares the canvas
text representations and uses ``text_content`` for field extraction.

The example reads the first page of a fictional :download:`weekly service desk
summary <pdfs/example-text-service-desk.pdf>` and extracts:

* the report number;
* the reporting team; and
* the overall status code.

.. image:: img/example-text-service-desk.png
   :alt: First page of the sample weekly service desk summary PDF: a title, report fields, a bar chart of tickets per day, short highlights and a branch checklist
   :width: 60%

Open the document and render its first page:

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> fd = open(file_name, "rb")
  >>> viewer = SimplePDFViewer(fd)
  >>> viewer.render()


Each PDF page has one or more content streams. A stream may contain text,
images, graphics-state changes, positioning instructions, and other operators.
This example focuses on text blocks.

``BT`` and ``ET`` operators delimit a text object. SimplePDFViewer interprets
the relevant operators and encodings so the canvas can expose decoded strings.


.. doctest::

  >>> markdown = viewer.canvas.text_content
  >>> markdown
  "... BT\n/F1 6 Tf\n0.35 0.35 0.35 rg\n314.172 TL\n40 617 Td\n(REPORT NUMBER *) Tj\n ..."

This content includes font and positioning operators plus a decoded string.

.. doctest::

  >>> viewer.canvas.strings
  ['W', 'eekly ', 'Ser', 'vice ', 'Desk ', 'Summary', 'W', 'EEK ', ...]

The title is drawn by one ``TJ`` operator with kerning numbers, so
``strings`` holds its pieces and ``grouped_strings`` joins them back:

.. doctest::

  >>> viewer.canvas.grouped_strings[:2]
  ['Weekly Service Desk Summary', 'W']

The small-caps subtitle ("Week Seven Report") is drawn as separate runs
(``'W'``, ``'EEK '``, ``'S'``, ...). Join fragments with ``""`` and add your
own separators where a producer positions each run itself and emits no space
character between them.

The text-related :class:`~pdfreader.viewer.SimpleCanvas` attributes are:

- :attr:`~pdfreader.viewer.SimpleCanvas.text_content` contains content-stream
  operators and decoded strings. It is useful when extraction depends on
  nearby PDF operators.

- :attr:`~pdfreader.viewer.SimpleCanvas.strings` contains decoded fragments in
  content-stream order without the surrounding operators.

- :attr:`~pdfreader.viewer.SimpleCanvas.grouped_strings` groups decoded text by
  each ``Tj`` or ``TJ`` text-showing operator. Numeric positioning adjustments
  do not insert spaces, and numeric-only arrays produce no entry.

If these representations contain missing or unexpected characters because the
PDF does not provide a reliable Unicode mapping, use
:doc:`../text-extraction` to inspect the raw font codes and add a
document-local resolver. The resolver does not reconstruct visual layout.


Parse decoded content-stream text
---------------------------------

At this point, ``markdown`` contains decoded text and the surrounding PDF
content operators.

.. doctest::

  >>> isinstance(markdown, str)
  True

Save it as a text file for inspection:

.. doctest::

  >>> with open("example-text-content.txt", "w", encoding="utf-8") as f:
  ...     f.write(markdown)
  5232

The example writes ``example-text-content.txt`` in the current directory.
The content can then be processed with string operations, regular expressions,
or an application-specific parser:

.. doctest::

  >>> reporting_team = markdown.split('(REPORTING TEAM *)', 1)[1].split('(', 1)[1].split(')',1)[0]
  >>> reporting_team
  'Branch Systems Team'

  >>> report_number = markdown.split('(REPORT NUMBER *)', 1)[1].split('(', 1)[1].split(')',1)[0]
  >>> report_number
  'WK-2031-07'

  >>> overall_status = markdown.split('(OVERALL STATUS CODE)', 1)[1].split('(', 1)[1].split(')',1)[0]
  >>> overall_status
  '2'

Common errors
-------------

``InvalidPasswordError``
  The PDF is encrypted and no password, or a wrong one, was supplied. Open the
  file with ``SimplePDFViewer(fd, password="...")``. The bundled
  ``encrypted-board-memo.pdf`` raises this error without a password and
  renders with ``password="qwerty"``.

``PageDoesNotExist``
  ``viewer.navigate(n)`` was called with a page number outside the document.
  Pages are numbered from 1.

Empty ``strings`` on a page that shows text
  The text may be an image (a scanned page) or live inside a form XObject. See
  :doc:`extract_image` and :doc:`extract_form_text`.

Missing or odd characters
  The font has no usable Unicode mapping. See :doc:`../text-extraction`.

You can reproduce the first two errors with the bundled samples:

.. doctest::

  >>> from pdfreader.exceptions import InvalidPasswordError
  >>> encrypted = os.path.join(samples_dir, "encrypted-board-memo.pdf")
  >>> try:
  ...     SimplePDFViewer(open(encrypted, "rb")).render()
  ... except InvalidPasswordError as error:
  ...     print(error)
  The PDF password is incorrect or access is not permitted.
  >>> protected = SimplePDFViewer(open(encrypted, "rb"), password="qwerty")
  >>> protected.render()
  >>> "".join(protected.canvas.strings)[:12]
  'Harbourlight'
  >>> from pdfreader import PageDoesNotExist
  >>> try:
  ...     protected.navigate(99)
  ... except PageDoesNotExist as error:
  ...     print(type(error).__name__, error)
  PageDoesNotExist Page 99 does not exist.

Useful links
------------

* :doc:`task-recipes` for other extraction tasks.

* `PDF 1.7 text (section 9) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=237>`_
* `PDF 1.7 graphics state (section 8.4) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=121>`_
* :doc:`../text-extraction`
