#!/usr/bin/python
import sys

if sys.version_info[:2] < (3, 6):
    raise RuntimeError("Python version >= 3.6 required.")

version = '0.4.0.dev0'


import os.path

import setuptools
from setuptools import setup, find_packages, Command
from setuptools.command.build_py import build_py

def _setuptools_at_least(major):
    try:
        return int(setuptools.__version__.split(".")[0]) >= major
    except ValueError:
        return False


# PEP 639: setuptools 77 and newer write the license as an SPDX expression
# (License-Expression) and reject the license classifier next to it; older
# setuptools, which still build this package on Python 3.6 to 3.8, only know
# the free-text "license" field and the classifier.
if _setuptools_at_least(77):
    LICENSE_ARGS = {"license_expression": "MIT"}
    LICENSE_CLASSIFIERS = []
else:
    LICENSE_ARGS = {"license": "MIT"}
    LICENSE_CLASSIFIERS = ["License :: OSI Approved :: MIT License"]


with open("README.rst") as f:
    try:
        readme_content = f.read()
    except:
        readme_content = ""


_HAVE_SPHINX = True
try:
    from sphinx.cmd import build as sphinx
except ImportError:
    try:
        import sphinx
    except ImportError:
        _HAVE_SPHINX = False


class build_py_without_tests(build_py):
    """Leave test modules out of built distributions (the wheel).

    The tests need fixtures (benchmarks/, scripts/, doc/examples) that are
    shipped in the source distribution only. ``sdist`` is not affected: it
    collects sources through ``get_source_files``, not ``build_module``.
    """

    def build_module(self, module, module_file, package):
        name = os.path.basename(str(module_file))
        if name == "tests.py" or (name.startswith("test_")
                                  and name.endswith(".py")):
            return None
        return build_py.build_module(self, module, module_file, package)


class doc(Command):

    description = "Generate or Test Documentation"

    user_options = [("test", "t",
                     "Run Doctests instead of generating documentation")]

    boolean_options = ["test"]

    def initialize_options(self):
        self.test = False

    def finalize_options(self):
        pass

    def run(self):

        if not _HAVE_SPHINX:
            raise RuntimeError(
                "You must install Sphinx to build or test the documentation.")

        if self.test:
            path = os.path.join(
                os.path.abspath('.'), "doc", "_build", "doctest")
            mode = "doctest"
        else:
            path = os.path.join(
                os.path.abspath('.'), "doc", "_build", version)
            mode = "html"

            try:
                os.makedirs(path)
            except:
                pass

        sphinx_args = ["-E", "-b", mode, "doc", path]

        if hasattr(sphinx, 'build_main'):
            status = sphinx.build_main(sphinx_args)
        else:
            status = sphinx.main(sphinx_args)

        if status:
            raise RuntimeError("documentation step '%s' failed" % (mode,))

        sys.stdout.write("\nDocumentation step '%s' performed, results here:\n"
                         "   %s/\n" % (mode, path))


class test(Command):
    description = "Run tests"
    user_options = []

    def initialize_options(self):
        pass

    def finalize_options(self):
        pass

    def run(self):
        # Installing required packages, running egg_info are
        # part of normal operation for setuptools.command.test.test
        if self.distribution.install_requires:
            self.distribution.fetch_build_eggs(
                self.distribution.install_requires)
        self.run_command('egg_info')

        import unittest
        from pdfreader.tests import suite
        runner = unittest.TextTestRunner()
        result = runner.run(suite())
        sys.exit(not result.wasSuccessful())


setup(name="pdfreader",
      version=version,
      description=("Read PDF structure and extract text, images, forms, "
                   "annotations, metadata, and other PDF objects"),
      long_description=readme_content,
      long_description_content_type='text/x-rst',
      author="Maksym Polshcha",
      author_email="maxp@sterch.net",
      maintainer="Maksym Polshcha",
      maintainer_email="maxp@sterch.net",
      url="https://github.com/maxpmaxp/pdfreader",
      project_urls={
          "Documentation": "https://pdfreader.readthedocs.io/en/latest/",
          "Source": "https://github.com/maxpmaxp/pdfreader",
          "Issues": "https://github.com/maxpmaxp/pdfreader/issues",
      },
      keywords=[
          "pdf", "pdf reader", "pdf parser", "pdf extraction",
          "text extraction", "pdf forms", "pdf images", "fonts", "cmap",
          "unicode", "glyphs",
      ],
      license_files=["LICENSE", "THIRD-PARTY-NOTICES"],
      python_requires=">=3.6",
      classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Intended Audience :: Developers",
        "Operating System :: MacOS :: MacOS X",
        "Operating System :: POSIX",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.6",
        "Programming Language :: Python :: 3.7",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Programming Language :: Python :: 3.14",
        "Topic :: Software Development",
        "Topic :: Software Development :: Libraries :: Python Modules",
      ] + LICENSE_CLASSIFIERS,

      packages=find_packages(exclude=["doc"]),
      package_data={'doc': ['doc/*'],
                    'pdfreader': ['*.pyi', 'py.typed'],
                    'pdfreader.codecs': ['cmaps/*', '*.pyi'],
                    'pdfreader.types': ['*.pyi'],
                    'pdfreader.viewer': ['*.pyi']},
      zip_safe=False,
      install_requires=['bitarray>=2.9.2,<3; python_version < "3.7"',
                        'bitarray>=2.9.2; python_version >= "3.7"',
                        'pillow>=7.1.0',
                        'pycryptodome>=3.19.1',
                        'python-dateutil>=2.8.1',
                        'importlib_resources>=5.4,<6; python_version < "3.9"'],
      extras_require={
          'test': [
              'coverage[toml]>=5.5,<6; python_version < "3.7"',
              'coverage[toml]>=7.0; python_version >= "3.7"',
              'flake8>=3.9,<4; python_version < "3.8"',
              'flake8>=7.0; python_version >= "3.8"',
              'importlib-metadata<5; python_version < "3.8"',
          ],
          'typing': [
              'mypy==0.971; python_version < "3.8"',
              'mypy>=1.13,<3; python_version >= "3.8"',
          ],
          'docs': [
              'sphinx>=4.5,<5; python_version < "3.8"',
              'sphinx>=7.0; python_version >= "3.8"',
              'setuptools<81',
          ],
      },
      entry_points={
        'console_scripts':
                ['pdfreader=pdfreader.cli:main'],
      },
      cmdclass={"build_py": build_py_without_tests,
                "doc": doc,
                "test": test},
      **LICENSE_ARGS
  )
