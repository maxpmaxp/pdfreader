.. meta::
   :description: Understand pdfreader support for PDF 1.7 and PDF 2.0 files, including tested header recognition and feature-level compatibility limits.
   :og:title: Check PDF version compatibility with pdfreader
   :og:description: See which PDF 1.7 and PDF 2.0 boundaries pdfreader recognizes and how to report a feature-specific failure.
   :og:site_name: pdfreader documentation
   :og:type: article

Check PDF version compatibility with pdfreader
==============================================

pdfreader targets the PDF 1.7 data model. It also recognizes the standard
``%PDF-2.0`` file header and exposes ``2.0`` through
:attr:`PDFDocument.header <pdfreader.document.PDFDocument.header>`.

Recognizing a PDF 2.0 header does not mean that every feature introduced by
ISO 32000-2 is implemented. PDF 2.0 files that use syntax and objects already
supported by pdfreader may work without changes, while newer feature-specific
objects or semantics still need separate implementation and tests.

Current compatibility boundary
------------------------------

.. list-table::
   :header-rows: 1
   :widths: 35 20 45

   * - Capability
     - Status
     - Notes
   * - PDF 1.x file-header recognition
     - Supported
     - Covered by parser tests for representative PDF 1.x versions.
   * - PDF 2.0 file-header recognition
     - Supported
     - ``%PDF-2.0`` is parsed and reported as version ``2.0``.
   * - PDF 2.0 feature compliance
     - Feature-specific
     - Complete ISO 32000-2 compliance is not currently claimed.

Report a PDF 2.0 problem
------------------------

When a PDF 2.0 file fails, open a focused issue in the
`GitHub issue tracker <https://github.com/maxpmaxp/pdfreader/issues>`_. Include
a minimal shareable PDF when possible, the operation that fails, the exception
or incorrect result, and the expected behavior. Tracking concrete features
separately keeps compatibility claims reproducible and testable.
