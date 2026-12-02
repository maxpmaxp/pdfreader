.. meta::
   :description: Python pdfreader examples for task-oriented PDF text, image, form, font, annotation, and raw-object extraction.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: pdfreader examples by task
   :og:description: Working Python examples for common PDF extraction and object-inspection tasks.
   :og:site_name: pdfreader documentation
   :og:type: article

Examples by task
================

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
