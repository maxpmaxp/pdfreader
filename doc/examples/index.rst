.. meta::
   :description: Find the pdfreader example for your task: extract PDF text, images, form values, fonts and CMaps, or read raw PDF objects in Python. All code is tested.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: pdfreader examples: extract text, images, forms and fonts from PDFs in Python
   :og:description: Working Python examples for common PDF extraction and object-inspection tasks.
   :og:site_name: pdfreader documentation
   :og:type: article

pdfreader examples: which page solves my task?
==============================================

Every example in this section runs against the sample PDFs in the repository,
and the documentation build executes it, so the printed output is what you
get. Start with the table, then open the page.

=========================================================  ==========================================
I want to...                                               Open
=========================================================  ==========================================
Get the text of a page                                     :doc:`extract_page_text`
Read values drawn inside forms                             :doc:`extract_form_text`
Save embedded pictures and masks as PNG/JPEG               :doc:`../images`, :doc:`extract_image`
Pull invoice fields, annotations, fonts or glyph data      :doc:`task-recipes`
Fix garbled or missing characters                          :doc:`../text-extraction`
Save an embedded font file                                 :doc:`extract_fonts`
Read a font's Unicode CMap                                 :doc:`extract_cmap`
Walk the catalog, page tree and raw streams                :doc:`navigate_objects`
Decide between ``PDFDocument`` and ``SimplePDFViewer``     :doc:`document_vs_viewer`
Add FastAPI uploads, batch jobs or an OCR fallback         :doc:`integration-recipes`
Read metadata                                              :doc:`../metadata`
Read interactive form fields (AcroForm, read-only)         :doc:`../forms`
Read embedded files (attachments), portfolios              :doc:`../attachments`
List digital signatures (metadata only, not verified)      :doc:`../signatures`
Process large files or many pages                          :doc:`../large-files`, :doc:`../streaming`
Open an encrypted PDF                                      :doc:`../tutorial`
Handle a damaged PDF                                       :doc:`../malformed-pdfs`
Short answers to common questions                          :doc:`../faq`
=========================================================  ==========================================

pdfreader is a pure-Python parser. It does not do OCR, rendering to images,
or layout reconstruction; see :doc:`../comparison` for alternatives.

Details by group
----------------

Start with :doc:`document_vs_viewer` if you are unsure whether your task needs
raw PDF objects or interpreted page content.

Task-oriented recipes
---------------------

:doc:`task-recipes`
  Choose a current API for common extraction tasks and review output semantics,
  limitations, and failure modes before adapting a recipe.

Extract page content
--------------------

:doc:`extract_page_text`
  Decode strings, preserve text-showing groups, or inspect text operators. For
  missing font mappings, continue with :doc:`../text-extraction`.

:doc:`extract_image`
  Extract image XObjects, inline images, and image masks.

:doc:`extract_form_text`
  Render form XObjects and collect their decoded text.

Inspect document resources
--------------------------

:doc:`extract_fonts`
  Locate and save an embedded font stream.

:doc:`extract_cmap`
  Read the character map associated with a PDF font.

:doc:`navigate_objects`
  Browse raw objects and locate an object by number and generation.

.. toctree::
   :hidden:

   document_vs_viewer
   task-recipes
   extract_image
   extract_page_text
   extract_form_text
   extract_cmap
   extract_fonts
   navigate_objects
