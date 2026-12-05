filter_names = ('Crypt',)


def decode(binary, params):
    """ Returns the data unchanged.

        Stream data is decrypted by the security handler while the document is read,
        before any filter runs, so the ``Crypt`` filter has nothing left to do.
        A stream whose ``Crypt`` filter names ``Identity`` is not decrypted at all.
    """
    return binary
