from collections import OrderedDict
from collections.abc import MutableMapping


def _validate_limit(name, value):
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or value < 1
    ):
        raise ValueError("{} must be a positive integer or None".format(name))
    return value


class CacheLimits(object):
    """Optional limits for document and viewer caches.

    ``None`` keeps the historical unlimited behavior. Limits are opt-in and
    count entries, not bytes.

    >>> limits = CacheLimits(resolved_objects=128, pages=8, canvases=4)
    >>> limits.resolved_objects, limits.pages, limits.canvases
    (128, 8, 4)
    >>> CacheLimits(cmaps=0)
    Traceback (most recent call last):
    ...
    ValueError: cmaps must be a positive integer or None
    """

    names = (
        "resolved_objects",
        "registry_objects",
        "decoders",
        "cmaps",
        "pages",
        "canvases",
    )

    def __init__(
        self,
        resolved_objects=None,
        registry_objects=None,
        decoders=None,
        cmaps=None,
        pages=None,
        canvases=None,
    ):
        values = locals()
        for name in self.names:
            setattr(self, name, _validate_limit(name, values[name]))

    def __repr__(self):
        values = ", ".join(
            "{}={!r}".format(name, getattr(self, name))
            for name in self.names
        )
        return "CacheLimits({})".format(values)


def normalize_cache_limits(limits):
    if limits is None:
        return CacheLimits()
    if not isinstance(limits, CacheLimits):
        raise TypeError("cache_limits must be a CacheLimits instance or None")
    return limits


def create_cache(max_size):
    """Keep raw-dict performance unless bounded behavior is requested."""
    return {} if max_size is None else LRUCache(max_size)


def mapping_cache_statistics(mapping):
    if hasattr(mapping, "statistics"):
        return mapping.statistics
    return {
        "max_size": None,
        "size": len(mapping),
        "hits": None,
        "misses": None,
        "evictions": None,
    }


class LRUCache(MutableMapping):
    """A small dict-compatible LRU cache with cumulative statistics.

    The cache is **not thread-safe**. A bounded cache reorders entries on every
    read (pop and reinsert), so concurrent readers can raise a spurious
    ``KeyError`` for a key that is present. Use one ``PDFDocument`` or viewer
    per thread, or serialize all access with your own lock.
    """

    def __init__(self, max_size=None):
        self.max_size = _validate_limit("max_size", max_size)
        self._data = {} if max_size is None else OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def __getitem__(self, key):
        try:
            if self.max_size is None:
                value = self._data[key]
            else:
                value = self._data.pop(key)
        except KeyError:
            self._misses += 1
            raise
        if self.max_size is not None:
            self._data[key] = value
        self._hits += 1
        return value

    def __setitem__(self, key, value):
        if self.max_size is not None and key in self._data:
            self._data.pop(key)
        self._data[key] = value
        if self.max_size is not None and len(self._data) > self.max_size:
            self._data.popitem(last=False)
            self._evictions += 1

    def __delitem__(self, key):
        del self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)

    def __contains__(self, key):
        return key in self._data

    def clear(self):
        self._data.clear()

    def reset_statistics(self):
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @property
    def statistics(self):
        return {
            "max_size": self.max_size,
            "size": len(self),
            "hits": self._hits,
            "misses": self._misses,
            "evictions": self._evictions,
        }
