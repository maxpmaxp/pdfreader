``from_pdf_datetime`` and the ``CreationDate`` / ``ModDate`` metadata accept the
short PDF date forms (``D:2021``, ``D:20210212``, ``D:...Z``, ``+01'00`` and
``+01`` offsets) and leave dates with an offset of 24 hours or more or a
lowercase ``z`` as the original string, so ``--json`` no longer exits with an
error for the whole document
