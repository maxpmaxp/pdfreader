=========================
Contributing to pdfreader
=========================

*pdfreader* is an open source project. You're welcome to contribute:

* Code patches
* Bug reports
* Patch reviews
* Introduce new features
* Documentation improvements


*pdfreader* uses GitHub `issues <https://github.com/maxpmaxp/pdfreader/issues>`_ to keep track of bugs,
feature requests, etc.

Tests and coverage
==================

Install the test dependencies and run the complete suite with branch coverage::

    python -m pip install ".[test]"
    python -m coverage run -m pdfreader.tests
    python -m coverage report

The coverage configuration in ``pyproject.toml`` enforces the repository's
current coverage floor. The floor is a ratchet: changes must preserve or
improve the measured coverage rather than lowering the configured threshold.
