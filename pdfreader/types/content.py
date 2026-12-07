from copy import deepcopy

from ..pillow import PILImageMixin
from ..types.native import apply_filter_multi

#: Largest decoded inline image data (bytes) that is kept for the next ``filtered`` call.
#: A larger result is decoded again instead, so that an image object never pins a large buffer.
_MAX_CACHED_FILTERED_SIZE = 4 * 1024 * 1024


class StreamContent(object):

    @property
    def as_source_code(self):
        """ Shall return a string containing meaningful PDF source for the object """
        raise NotImplementedError


class InlineImage(PILImageMixin, StreamContent):
    """ BI/ID/EI operators content.

        Inline image looks like a stream-based object but really it is not.
        We just follow Stream interface to have an option to interact with InlineImage
        the same way as with XObject/Image

    """
    #: key-value image properties
    dictionary = None
    #: bytes, encoded image stream
    data = None
    #: resources of the page or form that drew the image, set by the viewers; ``to_Pillow()`` uses
    #: them to resolve a named colour space when it is called without ``resources``
    resources = None

    def __init__(self, entries, data):
        self.dictionary = entries
        self.data = data

    @property
    def Filter(self):
        return self.dictionary.get('Filter') or self.dictionary.get('F')

    @property
    def Width(self):
        return self.dictionary.get('Width') or self.dictionary.get('W')

    @property
    def Height(self):
        return self.dictionary.get('Height') or self.dictionary.get('H')

    @property
    def ColorSpace(self):
        return self.dictionary.get('ColorSpace') or self.dictionary.get('CS')

    @property
    def BitsPerComponent(self):
        return self.dictionary.get('BitsPerComponent') or self.dictionary.get('BPC')

    @property
    def Decode(self):
        return self.dictionary.get('Decode') or self.dictionary.get('D')

    @property
    def DecodeParms(self):
        return self.dictionary.get('DecodeParms') or self.dictionary.get('DP')

    @property
    def Intent(self):
        return self.dictionary.get('Intent')

    def _entry(self, name, abbreviation):
        """ The value under the full key or, when it is absent, under the inline image abbreviation """
        if name in self.dictionary:
            return self.dictionary[name]
        return self.dictionary.get(abbreviation)

    @property
    def Interpolate(self):
        return self._entry('Interpolate', 'I')

    @property
    def ImageMask(self):
        return self._entry('ImageMask', 'IM')

    @property
    def filtered(self):
        """ :return: bytes, decoded image stream as it defined by image properties """
        data, filters, params = self.data, self.Filter, self.DecodeParms
        cached = self.__dict__.get('_filtered_cache')
        if cached is not None and cached[0] == (data, filters, params):
            return cached[1]
        result = apply_filter_multi(filters, data, params)
        if isinstance(result, bytes) and result is not data and len(result) <= _MAX_CACHED_FILTERED_SIZE:
            # Decoding is repeated by every to_Pillow() call, so the result is kept for as long
            # as the data and the filter entries are equal to the ones it was made from
            snapshot = (bytes(data) if isinstance(data, bytearray) else data,
                        deepcopy(filters), deepcopy(params))
            self.__dict__['_filtered_cache'] = (snapshot, result)
        return result


class Operator(StreamContent):
    """ Page content stream operator. For example: */F01 12 Tf*

    """
    #: operator name
    name = None
    #: list of operands
    args = None

    def __init__(self, name, args):
        self.name = name
        self.args = args


if __name__ == "__main__":
    import doctest
    doctest.testmod()
