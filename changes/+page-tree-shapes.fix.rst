page-tree traversal: a page-tree node listed twice in ``/Kids`` is no longer
reported as ``Cyclic page tree`` (its pages count once; a real ancestor cycle
still raises), a page without ``/Type`` is accepted like a node without it, a
``/Kids`` entry that is not a page or node is skipped with a warning instead of
hiding every later page, ``page(True)`` raises ``TypeError``, and ``page()``,
``pages()`` and ``metadata`` raise ``NavigationException`` on a closed document
