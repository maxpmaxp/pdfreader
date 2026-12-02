.. meta::
   :description: Extract decoded text from PDF form XObjects with SimplePDFViewer and their nested SimpleCanvas data.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Extract text from PDF form XObjects
   :og:description: Render PDF forms and collect decoded text from their nested canvas data.
   :og:site_name: pdfreader documentation
   :og:type: article


.. testsetup::

  from pdfreader import SimplePDFViewer
  import os.path
  file_name = os.path.join(samples_dir, 'example-form.pdf')


Extract text from PDF form XObjects
===================================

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
