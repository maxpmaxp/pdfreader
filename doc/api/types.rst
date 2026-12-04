.. meta::
   :description: API reference for pdfreader catalog, page, stream, image, form, inline-image, and content-operator types.
   :og:title: Reference pdfreader PDF object types
   :og:description: Look up the Python types returned while navigating PDF structure or rendering page content with pdfreader.
   :og:site_name: pdfreader documentation
   :og:type: article

Reference pdfreader PDF object types
====================================

These classes represent dictionaries, arrays, streams, pages, resources, and
content-stream objects resolved by :class:`~pdfreader.document.PDFDocument` or
produced while :class:`~pdfreader.viewer.SimplePDFViewer` renders a page. Start
with :doc:`index` to choose an API layer, or use
:doc:`../examples/document_vs_viewer` for a task-based comparison.

 .. autoclass:: pdfreader.types.objects.DictBasedObject

 .. autoclass:: pdfreader.types.objects.StreamBasedObject

    .. autoproperty:: filtered

    .. autoproperty:: length

    .. attribute:: declared_length

       What the file declared as ``/Length``: an integer, an
       :class:`~pdfreader.types.native.IndirectReference`, another object, or
       ``None`` when missing. See :ref:`malformed-stream-lengths`.

 .. autoclass:: pdfreader.types.native.Stream

    .. autoproperty:: length

    ``declared_length`` is the ``/Length`` as the file declared it (an
    integer, an :class:`~pdfreader.types.native.IndirectReference`, another
    object or ``None``); ``length`` is ``len(stream.stream)``.

 .. autoclass:: pdfreader.types.objects.ArrayBasedObject

 .. autoclass:: pdfreader.types.objects.Catalog

 .. autoclass:: pdfreader.types.objects.PageTreeNode

    .. automethod:: pages

 .. autoclass:: pdfreader.types.objects.Page

 .. autoclass:: pdfreader.types.objects.Image

    .. autoproperty:: filtered
    .. automethod:: to_Pillow


 .. autoclass:: pdfreader.types.objects.Form

    .. autoproperty:: filtered

 .. autoclass:: pdfreader.types.objects.XObject

    .. autoproperty:: filtered

 .. autoclass:: pdfreader.types.content.InlineImage

    .. autoattribute:: dictionary
      :annotation:
    .. autoattribute:: data
      :annotation:
    .. autoproperty:: filtered
    .. automethod:: to_Pillow

 .. autoclass:: pdfreader.types.content.Operator

    .. autoattribute:: name
      :annotation:
    .. autoattribute:: args
      :annotation:
