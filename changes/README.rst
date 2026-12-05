Changelog fragments
===================

Pull requests do not edit ``CHANGELOG.txt`` (every parallel pull request would
conflict on the same lines). Add one small file to this directory instead; the
release pull request compiles all fragments into ``CHANGELOG.txt``.

File name
---------

``<number>.<type>.rst``, where ``<number>`` is the pull request (or issue)
number, or ``+<slug>.<type>.rst`` (letters, digits, ``-``, ``_``) for an entry
without a number. ``<type>`` is one of:

================  ==============================  =======================
Type              Use for                         CHANGELOG.txt section
================  ==============================  =======================
``fix``           bug fixes                       Fixes
``feature``       new behavior or API             New features
``performance``   speed or memory                 Performance
``breaking``      anything users must act on      Upgrade notes
``docs``          documentation of note           Documentation
``misc``          packaging, tooling, other       Other changes
``skip``          no entry needed (see below)     (nothing)
================  ==============================  =======================

One file holds one entry; use several files (``+slug`` names) for several
entries or types.

Content
-------

The entry text, as reStructuredText, in the style of ``CHANGELOG.txt``: plain
sentences, double backticks for code. It may span several lines. Do not add the
leading ``- ``; it is added when the fragments are compiled::

    raise ``ParserException`` instead of ``RecursionError`` for arrays nested
    more than 100 levels deep

When a fragment is required
---------------------------

CI (the ``changelog`` job) fails a pull request that changes ``pdfreader/``,
``scripts/``, ``benchmarks/``, ``doc/`` or ``setup.py`` without adding a
fragment. Changes that only touch test modules (``test_*.py``) are exempt. When
the change really deserves no entry (a typo, a refactoring, CI or tooling), add
an empty ``<number>.skip.rst`` (``+<slug>.skip.rst`` works too). Skip fragments
are removed at release time and never appear in the changelog.

Check locally with ``python scripts/changelog_fragments.py check``.

At release time
---------------

The release pull request runs ``python scripts/changelog_fragments.py compile
--version X.Y.Z --write``. The entries are appended to the subsections of the
section for that version at the top of ``CHANGELOG.txt`` (created when
missing), the heading becomes ``pdfreader X.Y.Z``, and the fragment files are
deleted. Without ``--write`` it prints a diff instead.
