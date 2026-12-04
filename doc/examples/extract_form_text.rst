.. meta::
   :description: How to extract text and field values from PDF form XObjects in Python with pdfreader, using SimplePDFViewer and nested canvases. Tested examples.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: How to extract text from PDF form XObjects in Python
   :og:description: Render PDF forms and collect decoded text from their nested canvas data.
   :og:site_name: pdfreader documentation
   :og:type: article


.. testsetup::

  from pdfreader import SimplePDFViewer
  import os.path
  file_name = os.path.join(samples_dir, 'example-form.pdf')


How to extract form values and text from PDF form XObjects in Python
====================================================================

Some PDFs, such as government forms produced by a report generator, draw each
filled-in value as a separate *form XObject*. The page's top-level strings do
not contain those values. This page shows how to read them.

Shortest answer: render the page, then read the text of every nested canvas.

.. doctest::

  >>> with open(file_name, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)
  ...     viewer.render()
  ...     values = {name: "".join(form.strings) for name, form in viewer.canvas.forms.items() if form.strings}
  >>> len(viewer.canvas.forms), len(values)
  (31, 27)
  >>> values["Fm2"], values["Fm27"], values["Fm29"]
  ('05/31/2019', 'Page 1 of 6', 'CERTIFIED')

Resource names such as ``Fm2`` come from the producer and carry no meaning of
their own. Identify a value by its neighbouring labels or by comparing the
rendered page, as in the walkthrough below.

**Limits.** This reads text drawn on the page. It does not read interactive
AcroForm fields (the ``/AcroForm`` dictionary and its widget annotations); the
sample files used here contain none, so that case is not covered. Nested
forms inside forms are not expanded in this sample (``form.forms`` is empty);
inspect ``form.forms`` recursively if your file has them.

Most page text comes from the page's content streams and is available as shown
in :ref:`tutorial-texts` and :ref:`examples-parse-texts`.

Text can also appear inside form XObjects. A form is a reusable content stream
stored in page resources and invoked by a ``Do`` operator.

You can think of a form as a nested subpage with its own canvas data.

Have a look at one :download:`PDF form <pdfs/example-form.pdf>`.

Open the document. The viewer starts on the first page:

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> fd = open(file_name, "rb")
  >>> viewer = SimplePDFViewer(fd)

Render the page and look for the text under *B.3 SOC (ONET/OES) occupation
title* in the page's top-level strings:

.. image:: img/example-parse-form.png
   :alt: First page of the sample H-2A application form with the occupation title field highlighted
   :width: 60%

.. doctest::

  >>> viewer.render()
  >>> plain_text = "".join(viewer.canvas.strings)
  >>> "Farmworkers and Laborers" in plain_text
  False

The value is inside a form XObject rather than the page's top-level content.
The viewer stores rendered forms on the canvas:

.. doctest::

  >>> sorted(list(viewer.canvas.forms.keys()))
  ['Fm1', 'Fm10', 'Fm11', 'Fm12', 'Fm13', 'Fm14',...]

Each entry in ``viewer.canvas.forms`` maps a resource name to a nested
:class:`~pdfreader.viewer.SimpleCanvas`:

.. doctest::

  >>> form9_canvas = viewer.canvas.forms['Fm9']
  >>> "".join(form9_canvas.strings)
  'Farmworkers and Laborers, Crop, Nursery, and Greenhouse'

See `PDF 1.7 section 8.10
<https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=217>`_
for the form XObject specification.

Common errors
-------------

Empty ``viewer.canvas.forms``
  The page has no form XObjects, or you did not call ``viewer.render()`` after
  ``viewer.navigate(...)``. Navigation resets the canvas.

A value you can see in a PDF viewer is missing
  It may be an interactive form field, an annotation, or an image. Check
  ``viewer.canvas.images`` (:doc:`../images`) and the page annotations
  (see :doc:`task-recipes`).

Odd characters in a value
  See :doc:`../text-extraction`.

See :doc:`index` for other tasks and :doc:`extract_page_text` for top-level
page text.
