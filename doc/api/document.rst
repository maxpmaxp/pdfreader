.. meta::
   :description: PDFDocument API for lazy PDF object lookup, indexed page navigation, metadata, raw streams, cache limits, and cache statistics.
   :og:title: Inspect PDF structure with PDFDocument
   :og:description: Use PDFDocument to navigate PDF objects and pages, read metadata, and tune document caches.
   :og:site_name: pdfreader documentation
   :og:type: article

Inspect PDF structure with PDFDocument
======================================

:class:`~pdfreader.document.PDFDocument` reads the file structure and resolves
PDF objects lazily. Use it for catalogs, page trees, metadata, object numbers,
generations, and streams. It does not interpret page content operators; use
the :doc:`viewer` for decoded page content.

Use :class:`pdfreader.CacheLimits` to opt into bounded caches for large-file
or long-running workloads. See :doc:`../large-files`. To interpret page content,
continue with :doc:`viewer` or the task guide :doc:`../examples/document_vs_viewer`.

.. autoclass:: pdfreader.CacheLimits

.. autoclass:: pdfreader.PersistentIndex

   Persistent indexes are opt-in and are only written when an application
   explicitly calls PDFDocument.save_index.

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
      .. automethod:: save_index
      .. automethod:: close
