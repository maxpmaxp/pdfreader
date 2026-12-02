.. meta::
   :description: Install or upgrade the pdfreader Python package with pip, verify the installation, or install a development checkout from source.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Install pdfreader for Python
   :og:description: Supported Python versions and pip commands for installing, upgrading, and developing pdfreader.
   :og:site_name: pdfreader documentation
   :og:type: article

Install pdfreader
=================

pdfreader supports Python 3.6 and later. It is not compatible with Python 2.
Install it from the `Python Package Index
<https://pypi.org/project/pdfreader/>`_ with pip.

Install the latest release
--------------------------

Use the Python interpreter that will run your application::

  python -m pip install pdfreader

Verify that the package is available::

  python -c "import pdfreader; print(pdfreader.version)"

If your system has several Python installations, replace ``python`` with the
specific interpreter name, such as ``python3.12``.

Upgrade an existing installation
--------------------------------

Ask pip to install the newest available release::

  python -m pip install --upgrade pdfreader

To reproduce an environment, pin the version required by your application::

  python -m pip install "pdfreader==0.1.15"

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
already know the task, go directly to the :doc:`examples/index`.
