.. meta::
   :description: Install or upgrade pdfreader from PyPI with pip. Check supported Python versions or install a development checkout from source.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Install pdfreader for Python
   :og:description: Supported Python versions and pip commands for installing, upgrading, and developing pdfreader.
   :og:site_name: pdfreader documentation
   :og:type: article

Install pdfreader from PyPI
===========================

pdfreader is tested on Python 3.6 through Python 3.14. It is not compatible
with Python 2. Install it from the `Python Package Index
<https://pypi.org/project/pdfreader/>`_ with pip.

Install the latest release
--------------------------

Use the Python interpreter that will run your application::

  python -m pip install pdfreader

Verify that the package is available::

  python -c "import pdfreader; print(pdfreader.version)"

The command prints the installed version. pip also installs the required
dependencies (Pillow, pycryptodome, python-dateutil, and bitarray).
No external PDF engine is needed.

If your system has several Python installations, replace ``python`` with the
specific interpreter name, such as ``python3.12``.

Upgrade an existing installation
--------------------------------

Ask pip to install the newest available release::

  python -m pip install --upgrade pdfreader

To reproduce an environment, pin the version required by your application::

  python -m pip install "pdfreader==0.2.0"

Install from source
-------------------

Clone the repository and let pip install the checkout::

  git clone https://github.com/maxpmaxp/pdfreader.git
  cd pdfreader
  python -m pip install .

For an editable development installation with the test and documentation
tools::

  python -m pip install --editable ".[test,docs]"

Next steps
----------

Continue with the :doc:`tutorial` for a minimal extraction example. If you
already know the task, go directly to the :doc:`examples/index`. For large
files and long-running services, see :doc:`large-files`; for missing or
incorrectly mapped characters, see :doc:`text-extraction`.
