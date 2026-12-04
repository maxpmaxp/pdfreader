# -*- coding: utf-8 -*-
#
# pdfreader documentation build configuration file
#

import sys, os
sys.path[0:0] = [os.path.abspath('..')]

import pdfreader

# -- General configuration -----------------------------------------------------

# Add any Sphinx extension module names here, as strings. They can be extensions
# coming with Sphinx (named 'sphinx.ext.*') or your custom ones.
extensions = ['sphinx.ext.autodoc', 'sphinx.ext.doctest', 'sphinx.ext.coverage',
              'sphinx.ext.todo', 'sphinx.ext.intersphinx']

# Add any paths that contain templates here, relative to this directory.
templates_path = ['_templates']

# The suffix of source filenames.
source_suffix = '.rst'

# The master toctree document.
master_doc = 'index'

# General information about the project.
project = u'pdfreader'
copyright = u'Copyright (c) 2019-present Maksym Polshcha'
html_show_sphinx = False

# The version info for the project you're documenting, acts as replacement for
# |version| and |release|, also used in various other places throughout the
# built documents.
#
# The short X.Y version.
version = pdfreader.version
# The full version, including alpha/beta/rc tags.
release = pdfreader.version

# List of documents that shouldn't be included in the build.
unused_docs = []

# List of directories, relative to source directory, that shouldn't be searched
# for source files.
exclude_trees = ['_build']

# The reST default role (used for this markup: `text`) to use for all documents.
#default_role = None

# If true, sectionauthor and moduleauthor directives will be shown in the
# output. They are ignored by default.
#show_authors = False

# If true, the current module name will be prepended to all description
# unit titles (such as .. function::).
add_module_names = True

# The name of the Pygments (syntax highlighting) style to use.
pygments_style = 'sphinx'

# A list of ignored prefixes for module index sorting.
#modindex_common_prefix = []

# -- Options for extensions ----------------------------------------------------
autoclass_content = 'init'

doctest_path = [os.path.abspath('..')]

doctest_test_doctest_blocks = ''

samples_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'examples', 'pdfs')
output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_build', 'doctest-artifacts')

doctest_global_setup = """

import os.path
from pdfreader import PDFDocument
samples_dir = {!r}
output_dir = {!r}
os.makedirs(output_dir, exist_ok=True)
original_cwd = os.getcwd()
os.chdir(output_dir)

""".format(samples_dir, output_dir)

doctest_global_cleanup = """

os.chdir(original_cwd)

"""

# -- Options for HTML output ---------------------------------------------------

# Theme gratefully vendored from CPython source.
#html_theme = "pydoctheme"
#html_theme_path = ["."]
html_theme_options = {
    #'github_url': 'https://github.com/maxpmaxp/pdfreader',
}

# Additional static files.
html_static_path = ['examples/img', 'examples/pdfs']
# Canonical URL base: lets Sphinx emit <link rel="canonical"> on every page.
html_baseurl = 'https://pdfreader.readthedocs.io/en/latest/'
# Files copied verbatim to the site root (robots.txt, llms.txt).
html_extra_path = ['_extra']

# The name for this set of Sphinx documents.  If None, it defaults to
# "<project> v<release> documentation".
#html_title = None

# A shorter title for the navigation bar.  Default is the same as html_title.
#html_short_title = None

# The name of an image file (relative to this directory) to place at the top
# of the sidebar.
#html_logo = None

# The name of an image file (within the static path) to use as favicon of the
# docs.  This file should be a Windows icon file (.ico) being 16x16 or 32x32
# pixels large.
#html_favicon = None

# Add any paths that contain custom static files (such as style sheets) here,
# relative to this directory. They are copied after the builtin static files,
# so a file named "default.css" will overwrite the builtin "default.css".
#html_static_path = ['_static']

# Custom sidebar templates, maps document names to template names.
#html_sidebars = {}

# Additional templates that should be rendered to pages, maps page names to
# template names.
#html_additional_pages = {}

# If true, links to the reST sources are added to the pages.
#html_show_sourcelink = True

# If true, an OpenSearch description file will be output, and all pages will
# contain a <link> tag referring to it.  The value of this option must be the
# base URL from which the finished HTML is served.
#html_use_opensearch = ''

# If nonempty, this is the file name suffix for HTML files (e.g. ".xhtml").
#html_file_suffix = ''

# Output file base name for HTML help builder.
htmlhelp_basename = 'pdfreader' + release.replace('.', '_')


# -- Options for LaTeX output --------------------------------------------------

# The paper size ('letter' or 'a4').
#latex_paper_size = 'letter'

# The font size ('10pt', '11pt' or '12pt').
#latex_font_size = '10pt'

# Grouping the document tree into LaTeX files. List of tuples
# (source start file, target name, title, author, documentclass [howto/manual]).
latex_documents = [
  ('index', 'pdfreader.tex', u'pdfreader Documentation',
   u'Maksym polshcha', 'manual'),
]

# The name of an image file (relative to this directory) to place at the top of
# the title page.
#latex_logo = None

# For "manual" documents, if this is true, then toplevel headings are parts,
# not chapters.
#latex_use_parts = False

# Additional stuff for the LaTeX preamble.
#latex_preamble = ''

# Documents to append as an appendix to all manuals.
#latex_appendices = []

# If false, no module index is generated.
#latex_use_modindex = True


intersphinx_mapping = {
    'gevent': ('http://www.gevent.org/', None),
    'py': ('https://docs.python.org/3/', None),
}

intersphinx_timeout = 10

# -- Link checking (sphinx-build -b linkcheck) ------------------------------------

linkcheck_timeout = 15
linkcheck_retries = 3
linkcheck_workers = 5
linkcheck_anchors = False  # GitHub renders anchors with JavaScript
linkcheck_ignore = [
    r'https://github\.com/maxpmaxp/pdfreader/(issues|pull)/new.*',
    r'https://github\.com/maxpmaxp/pdfreader/releases/new.*',
    r'https?://localhost.*',
    r'https?://127\.0\.0\.1.*',
]

# -- Structured data (JSON-LD) -------------------------------------------------
#
# Every HTML page gets one schema.org SoftwareSourceCode block describing the
# project. Only facts that are true of the repository are emitted.

import json

_STRUCTURED_DATA = {
    '@context': 'https://schema.org',
    '@type': 'SoftwareSourceCode',
    'name': 'pdfreader',
    'description': ('Read-only, pure-Python library for parsing PDF files and '
                    'extracting text, images, forms, annotations, fonts and '
                    'metadata.'),
    'programmingLanguage': 'Python',
    'license': 'https://opensource.org/licenses/MIT',
    'codeRepository': 'https://github.com/maxpmaxp/pdfreader',
    'url': 'https://pdfreader.readthedocs.io/en/latest/',
    'sameAs': ['https://pypi.org/project/pdfreader/'],
    'version': release,
}


def _add_structured_data(app, pagename, templatename, context, doctree):
    # Escape "</" so the payload can never terminate the script element.
    payload = json.dumps(_STRUCTURED_DATA, indent=2).replace('</', '<\\/')
    tag = '\n<script type="application/ld+json">\n%s\n</script>\n' % payload
    context['metatags'] = context.get('metatags', '') + tag


def setup(app):
    app.connect('html-page-context', _add_structured_data)
    return {'parallel_read_safe': True, 'parallel_write_safe': True}
