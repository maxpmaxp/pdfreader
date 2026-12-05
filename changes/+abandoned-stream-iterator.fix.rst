an abandoned ``stream_pages`` iterator (``break``, an early ``return``,
``islice``) no longer leaves the viewer in extraction mode: the viewer holds
only a weak reference to its iterator and the iterator closes itself when it is
garbage collected, so later ``stream_pages`` calls work and ``render()`` is
complete again. ``doc/streaming.rst`` no longer claims that ``break`` stops the
stream
