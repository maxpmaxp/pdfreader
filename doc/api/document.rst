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

Constructor parameters: ``PDFDocument(fobj, password='', cache_limits=None,
index=None, use_mmap=False, limits=None)``. ``fobj`` is a seekable binary file object or a
path; ``password`` is tried for encrypted files (the empty string by default);
``use_mmap`` snapshots an eligible local file in memory (see
:doc:`../large-files`); ``limits`` is a :class:`pdfreader.SafetyLimits` (see
:doc:`../safety-limits`). ``PDFDocument`` is a context manager; ``close()``
releases the input it owns.

Use :class:`pdfreader.CacheLimits` to opt into bounded caches for large-file
or long-running workloads. See :doc:`../large-files`. To interpret page content,
continue with :doc:`viewer` or the task guide :doc:`../examples/document_vs_viewer`.

.. autoclass:: pdfreader.CacheLimits

.. autoclass:: pdfreader.SafetyLimits

   Per-document safety limits for hostile or corrupt files. Pass it as
   ``limits=`` to :class:`~pdfreader.document.PDFDocument` or
   :class:`~pdfreader.SimplePDFViewer`; see :doc:`../safety-limits`.

.. autoclass:: pdfreader.RecoveryReport
   :members: recovered, as_dict, MAX_EVENTS

.. autoclass:: pdfreader.RecoveryEvent
   :members: as_dict

.. autoclass:: pdfreader.PersistentIndex
   :members: load, save, remove, verify_modes, format_version

   Persistent indexes are opt-in and are only written when an application
   explicitly calls PDFDocument.save_index. ``verify`` is one of ``"full"``
   (default), ``"content"`` or ``"fast"``; ``last_load_status`` is
   ``"not_loaded"``, ``"missing"``, ``"loaded"`` or ``"invalid"``. See
   :doc:`../persistent-index`.

.. automodule:: pdfreader.document

   .. autoclass:: pdfreader.document.PDFDocument

      .. autoattribute:: root
      .. autoattribute:: header
      .. autoattribute:: trailer

      .. autoproperty:: encrypt
      .. autoproperty:: closed
      .. automethod:: obj_by_ref
      .. automethod:: deep_obj_by_ref

      .. autoproperty:: metadata
      .. autoproperty:: signatures
      .. autoproperty:: form
      .. autoproperty:: form_fields
      .. autoproperty:: attachments
      .. autoproperty:: portfolio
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

.. autoclass:: pdfreader.signatures.Signature

   Signature metadata as stored in the file; nothing is verified. See
   :doc:`../signatures` for the meaning of every attribute.

   Attributes: ``field_name``, ``filter``, ``sub_filter``, ``byte_range``,
   ``contents``, ``signing_time``, ``signing_time_raw``, ``name``, ``reason``,
   ``location``, ``contact_info``, ``is_doc_timestamp``, ``certificates``,
   ``has_certificate``, ``byte_range_valid``, ``signed_length``,
   ``trailing_bytes`` and ``covers_whole_file``. Instances are read-only,
   comparable and hashable.

.. autoclass:: pdfreader.forms.AcroForm

   The interactive form as stored; see :doc:`../forms`.

   Attributes: ``fields``, ``need_appearances``, ``has_xfa``,
   ``signature_flags``, ``default_appearance``, ``quadding`` and
   ``truncated``. Methods: ``get(name)`` and ``fields_on_page(page_number)``;
   iterating it or taking its ``len`` uses ``fields``. Instances are read-only.

.. autoclass:: pdfreader.forms.FormField

   Field attributes as stored; the flag helpers are ``read_only``,
   ``required``, ``no_export``, ``multiline``, ``password``, ``file_select``,
   ``do_not_spell_check``, ``do_not_scroll``, ``comb``, ``rich_text``,
   ``no_toggle_to_off``, ``radio``, ``pushbutton``, ``radios_in_unison``,
   ``combo``, ``edit``, ``sort``, ``multi_select`` and
   ``commit_on_selection_change``. Instances are read-only, comparable and
   hashable. See :doc:`../forms`.

.. autoclass:: pdfreader.forms.FormWidget
   :no-members:

.. autoclass:: pdfreader.forms.FormOption
   :no-members:

.. autoclass:: pdfreader.attachments.Attachment

   A file specification and its embedded file, as stored; the bytes are decoded
   only by ``read``, ``open`` and ``check``. See :doc:`../attachments` for the
   meaning of every attribute.

   Attributes: ``name``, ``unicode_name``, ``file_name``, ``dos_name``,
   ``mac_name``, ``unix_name``, ``tree_name``, ``description``, ``mime_type``,
   ``declared_size``, ``created``, ``modified``, ``created_raw``,
   ``modified_raw``, ``checksum``, ``relationship``, ``file_system``,
   ``has_embedded_data``, ``sources``, ``collection_item`` and ``problems``.
   Instances are read-only, comparable and hashable.

   .. automethod:: check
   .. automethod:: read
   .. automethod:: open

.. autoclass:: pdfreader.attachments.AttachmentList
   :no-members:

.. autoclass:: pdfreader.attachments.AttachmentCheck
   :no-members:

.. autoclass:: pdfreader.attachments.AttachmentSource
   :no-members:

.. autoclass:: pdfreader.attachments.Portfolio
   :no-members:

   Portfolio (collection) settings as stored; see :doc:`../attachments`.
   Attributes: ``schema``, ``view``, ``initial_document``, ``sort`` and
   ``truncated``.

.. autoclass:: pdfreader.attachments.CollectionField
   :no-members:

.. autoclass:: pdfreader.attachments.CollectionEntry
   :no-members:
