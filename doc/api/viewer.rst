.. meta::
   :description: SimplePDFViewer and SimpleCanvas API reference for extracting decoded text, images, forms, and annotations from PDF pages.

PDF page content API
====================

:class:`~pdfreader.viewer.SimplePDFViewer` uses a
:class:`~pdfreader.document.PDFDocument` to navigate pages and interprets each
page's content operators. After :meth:`~pdfreader.viewer.SimplePDFViewer.render`,
the viewer's :attr:`~pdfreader.viewer.SimplePDFViewer.canvas` contains the
extracted data for the current page. Navigation resets the canvas, so render
again after moving to another page.

Viewer
------

.. autoclass:: pdfreader.viewer.SimplePDFViewer

   .. autoproperty:: current_page
   .. autoattribute:: current_page_number
      :annotation:
   .. autoattribute:: gss
      :annotation:
   .. autoattribute:: canvas
      :annotation:
   .. autoattribute:: resources
      :annotation:

   .. autoproperty:: metadata
   .. automethod:: render
   .. automethod:: navigate
   .. automethod:: next
   .. automethod:: prev
   .. autoproperty:: annotations
   .. automethod:: __iter__
   .. automethod:: iter_pages

Canvas output
-------------

``strings`` contains decoded string fragments in content-stream order.
``grouped_strings`` preserves each text-showing operation as one group.
``text_content`` preserves decoded text alongside PDF content operators. None
of these values reconstructs visual paragraphs, columns, or tables.

.. autoclass:: pdfreader.viewer.SimpleCanvas

   .. autoattribute:: text_content
      :annotation:
   .. autoattribute:: strings
      :annotation:
   .. autoattribute:: grouped_strings
      :annotation:
   .. autoattribute:: annotations
      :annotation:
   .. autoattribute:: images
      :annotation:
   .. autoattribute:: inline_images
      :annotation:
   .. autoattribute:: forms
      :annotation:
   .. automethod:: copy

Graphics state and resources
----------------------------

.. autoclass:: pdfreader.viewer.GraphicsState

   .. autoattribute:: CTM
      :annotation:
   .. autoattribute:: LW
      :annotation:
   .. autoattribute:: LC
      :annotation:
   .. autoattribute:: LJ
      :annotation:
   .. autoattribute:: ML
      :annotation:
   .. autoattribute:: D
      :annotation:
   .. autoattribute:: RI
      :annotation:
   .. autoattribute:: I
      :annotation:
   .. autoattribute:: Font
      :annotation: [font_name, font_size]
   .. autoattribute:: Tc
      :annotation:
   .. autoattribute:: Tw
      :annotation:
   .. autoattribute:: Tz
      :annotation:
   .. autoattribute:: TL
      :annotation:
   .. autoattribute:: Tr
      :annotation:
   .. autoattribute:: Ts
      :annotation:

.. autoclass:: pdfreader.viewer.GraphicsStateStack

   .. autoproperty:: state
   .. automethod:: save_state
   .. automethod:: restore_state

.. autoclass:: pdfreader.viewer.Resources

.. autoclass:: pdfreader.viewer.PageDoesNotExist
