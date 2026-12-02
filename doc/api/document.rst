.. meta::
   :description: PDFDocument API reference for opening PDFs, iterating pages, reading metadata, and locating raw PDF objects.

PDF document structure API
==========================

:class:`~pdfreader.document.PDFDocument` reads the file structure and resolves
PDF objects lazily. Use it for catalogs, page trees, metadata, object numbers,
generations, and streams. It does not interpret page content operators; use
the :doc:`viewer` for decoded page content.

Use :class:`pdfreader.CacheLimits` to opt into bounded caches for large-file
or long-running workloads. See :doc:`../large-files`.

.. autoclass:: pdfreader.CacheLimits

.. automodule:: pdfreader.document

   .. autoclass:: pdfreader.document.PDFDocument

      .. autoattribute:: root
      .. autoattribute:: header
      .. autoattribute:: trailer

      .. autoproperty:: metadata
      .. autoproperty:: cache_statistics
      .. automethod:: pages
      .. automethod:: page
      .. automethod:: invalidate_page_tree
      .. autoproperty:: page_tree_statistics
      .. automethod:: build
      .. automethod:: locate_object
      .. automethod:: clear_caches
