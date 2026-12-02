.. meta::
   :description: Extract decoded strings, text-operation groups, or content-stream text from PDF pages with SimplePDFViewer.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Extract text from a PDF page
   :og:description: Compare decoded string fragments, grouped text operations, and content-stream text.
   :og:site_name: pdfreader documentation
   :og:type: article


.. testsetup::

  from pdfreader import SimplePDFViewer
  import os.path
  file_name = os.path.join(samples_dir, 'example-text-crash-report.pdf')

.. _examples-parse-texts:

Extract text from a PDF page
============================

The tutorial introduces :ref:`tutorial-texts`. This guide compares the canvas
text representations and uses ``text_content`` for field extraction.

The example reads the first page of a :download:`traffic crash report
<pdfs/example-text-crash-report.pdf>` and extracts:

* local report number;
* reporting agency name; and
* crash severity.

.. image:: img/example-text-crash-report.png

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
  "... BT\n/F3 6.0 Tf\n0 0 0 rg\n314.172 TL\n168.624 759.384 Td\n(LOCAL INFORMATION) Tj\n ..."

This content includes font and positioning operators plus a decoded string.

.. doctest::

  >>> viewer.canvas.strings
  ['LOCAL INFORMATION', 'P19010300000457', ...]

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

  >>> with open("example-crash-markdown.txt", "w") as f:
  ...     f.write(markdown)
  52643

The example writes ``example-crash-markdown.txt`` in the current directory.
The content can then be processed with string operations, regular expressions,
or an application-specific parser:

.. doctest::

  >>> reporting_agency = markdown.split('(REPORTING AGENCY NAME *)', 1)[1].split('(', 1)[1].split(')',1)[0]
  >>> reporting_agency
  'Ohio State Highway Patrol'

  >>> local_report_number = markdown.split('(LOCAL REPORT NUMBER *)', 1)[1].split('(', 1)[1].split(')',1)[0]
  >>> local_report_number
  '02-0005-02'

  >>> crash_severity = markdown.split('( ERROR)', 1)[1].split('(', 1)[1].split(')',1)[0]
  >>> crash_severity
  '1'

Useful links
------------

* `PDF 1.7 text (section 9) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=237>`_
* `PDF 1.7 graphics state (section 8.4) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=121>`_
* :doc:`../text-extraction`
