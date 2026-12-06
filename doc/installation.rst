.. meta::
   :description: Install or upgrade pdfreader from PyPI with pip. Check supported Python versions or install a development checkout from source.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Install pdfreader for Python
   :og:description: Supported Python versions and pip commands for installing, upgrading, and developing pdfreader.
   :og:site_name: pdfreader documentation
   :og:type: article

Install pdfreader from PyPI
===========================

Use this page to install pdfreader with pip, upgrade or pin it, or set up a
development checkout. pdfreader is tested on Python 3.6 through Python 3.14
(``python_requires >= 3.6``) and is not compatible with Python 2. Install it
from the `Python Package Index <https://pypi.org/project/pdfreader/>`_ with
pip.

Install the latest release
--------------------------

Use the Python interpreter that will run your application::

  python -m pip install pdfreader

Verify that the package is available::

  python -c "import pdfreader; print(pdfreader.version)"

The command prints the installed version. The installation also provides the
``pdfreader`` command (see :doc:`cli`)::

  pdfreader --version

pip installs the required dependencies: Pillow, pycryptodome,
python-dateutil and bitarray, plus ``importlib_resources`` on Python older than
3.9. No external PDF engine is needed. The wheel includes type stubs and a
``py.typed`` marker, so type checkers see the public API.

If your system has several Python installations, replace ``python`` with the
specific interpreter name, such as ``python3.12``.

Upgrade an existing installation
--------------------------------

Ask pip to install the newest available release::

  python -m pip install --upgrade pdfreader

To reproduce an environment, pin the version required by your application::

  python -m pip install "pdfreader==0.3.1"

``0.3.1`` is the latest release at the time of writing; see
`PyPI <https://pypi.org/project/pdfreader/#history>`_ for the current list.

Install from source
-------------------

Clone the repository and let pip install the checkout::

  git clone https://github.com/maxpmaxp/pdfreader.git
  cd pdfreader
  python -m pip install .

For an editable development installation, add the extras you need::

  python -m pip install --editable ".[test,docs,typing]"

.. list-table::
   :header-rows: 1
   :widths: 15 85

   * - Extra
     - Installs
   * - ``test``
     - coverage and flake8, for the test suite and lint check.
   * - ``typing``
     - mypy, used by ``scripts/check_stubs.py`` (a source checkout only).
   * - ``docs``
     - Sphinx, to build this documentation.

The extras ``test`` and ``docs`` are also published with the release;
``typing`` is available from a checkout of the current development version.

Run the test suite
~~~~~~~~~~~~~~~~~~

The test modules and their fixtures are part of the source distribution
(sdist) but not of the wheel, so ``python -m pdfreader.tests`` works from a
clone or an unpacked sdist, not from a package installed from a wheel. From a
checkout::

  python -m pdfreader.tests

See ``CONTRIBUTING.rst`` in the repository for the complete list of checks.

Next steps
----------

Continue with the :doc:`tutorial` for a minimal extraction example. If you
already know the task, go directly to the :doc:`examples/index`. For large
files and long-running services, see :doc:`large-files`; for missing or
incorrectly mapped characters, see :doc:`text-extraction`.
