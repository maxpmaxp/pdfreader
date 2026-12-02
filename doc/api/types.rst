.. meta::
   :description: API reference for pdfreader catalog, page, stream, image, form, inline-image, and content-operator types.

PDF object types
================

These classes represent dictionaries, arrays, streams, pages, resources, and
content-stream objects resolved by :class:`~pdfreader.document.PDFDocument` or
produced while :class:`~pdfreader.viewer.SimplePDFViewer` renders a page.

 .. autoclass:: pdfreader.types.objects.DictBasedObject

 .. autoclass:: pdfreader.types.objects.StreamBasedObject

    .. autoproperty:: filtered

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
