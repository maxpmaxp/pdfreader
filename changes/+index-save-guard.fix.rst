``PersistentIndex.save()`` and ``remove()`` only replace or delete a file that
is a pdfreader sidecar (or empty) and raise ``PersistentIndexError`` for any
other existing file, keep the permission bits of the sidecar they replace, and
report a missing or unwritable directory as ``PersistentIndexError``;
``save()`` no longer fails on Windows after publishing the sidecar because the
directory cannot be opened for ``fsync``
