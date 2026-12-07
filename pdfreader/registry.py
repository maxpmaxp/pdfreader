import logging
import weakref
log = logging.getLogger(__name__)

from .parsers import ObjStmParser
from .cache import create_cache, mapping_cache_statistics
from .types import Stream


class _ObjectStreamSource(object):

    def __init__(
        self, registry, key, stream, first_offset, payload, retain_stream
    ):
        self.registry = registry
        self.key = key
        self.first_offset = first_offset
        self._stream = stream if retain_stream else None
        self._stream_ref = weakref.ref(stream)
        self._payload = payload
        self._parser = self._new_parser(payload)

    def _new_parser(self, payload):
        parser = ObjStmParser(payload)
        if self.registry.depth_limit is not None:
            parser._depth_limit = self.registry.depth_limit
        return parser

    def attach(self, stream):
        self._stream_ref = weakref.ref(stream)
        if self._stream is not None:
            self._stream = stream

    def _get_stream(self):
        stream = self._stream or self._stream_ref()
        if stream is None:
            stream = self.registry.reload_object_stream(self.key)
        if stream is None:
            raise KeyError(self.key)
        self.attach(stream)
        return stream

    def object(self, number, offset):
        payload = self._payload
        if payload is None:
            stream = self._stream
            if stream is None:
                stream = self._get_stream()
            payload = stream.filtered
            self._payload = payload
            self._parser = self._new_parser(payload)
        return self._parser.object_at(number, self.first_offset, offset)

    def release(self, drop_stream=False):
        stream = self._stream or self._stream_ref()
        had_payload = self._payload is not None or (
            stream is not None and 'filtered' in stream.__dict__
        )
        self._payload = None
        self._parser = None
        if stream is not None:
            stream.__dict__.pop('filtered', None)
        if drop_stream:
            self._stream = None
        return had_payload


class Registry(object):

    """ Registry of known indirect objects  """

    def __init__(self, cache_size=None, depth_limit=None):
        self.cache_size = cache_size
        #: nesting depth limit of the object stream parsers (None: the module default)
        self.depth_limit = depth_limit
        self.known_indirect_objects = create_cache(cache_size)
        # id -> begin/end offsets. End means the next byte after obj
        # this may help to implement different indirect references resolution strategies
        self.indirect_object_offsets = {}
        self.next_brute_force_offset = None
        self._object_streams = {}
        self._compressed_objects = {}
        self._active_object_stream = None
        self._parsed_compressed_objects = set()
        self._object_stream_parsed = 0
        self._object_stream_evicted = 0
        self._object_loader = None

    def set_object_loader(self, loader):
        self._object_loader = loader

    def reload_object_stream(self, key):
        if self._object_loader is None or not isinstance(key, tuple):
            return None
        return self._object_loader(*key)

    def is_registered(self, n, gen):
        return (n, gen) in self.known_indirect_objects

    def register(self, obj, b_offset=None, e_offset=None, force=False):
        if force or not self.is_registered(obj.num, obj.gen):
            key = obj.num, obj.gen
            self.known_indirect_objects[key] = obj.val
            if key not in self.indirect_object_offsets or b_offset is not None:
                self.indirect_object_offsets[key] = (b_offset, e_offset)
            log.debug("Indirect object registered: {key} -> {val}".format(key=key, val=obj.val))

            if isinstance(obj.val, Stream):
                if obj.val.get("Type") == "ObjStm":
                    log.debug("Registering ObjStm {}".format(key))
                    self.register_object_stream(obj.val, key=key)

    def get(self, n, gen):
        key = n, gen
        if key in self.known_indirect_objects:
            return self.known_indirect_objects[key]

        entry = self._compressed_objects.get(key)
        if entry is None:
            return None
        source, offset = entry

        self._activate_object_stream(source)
        obj = source.object(n, offset)
        self._object_stream_parsed += 1
        self._parsed_compressed_objects.add(key)
        self.register(obj)
        return self.known_indirect_objects.get(key)

    def __getitem__(self, key):
        obj = self.get(*key)
        if obj is None and key not in self.known_indirect_objects:
            raise KeyError(key)
        return obj

    @property
    def object_stream_stats(self):
        """Object-stream index and materialization counters."""
        return {
            'indexed': len(self._compressed_objects),
            'parsed': self._object_stream_parsed,
            'cached': sum(
                key in self.known_indirect_objects
                for key in self._parsed_compressed_objects
            ),
            'evicted': self._object_stream_evicted,
        }

    @property
    def cache_statistics(self):
        """Resolved indirect-object cache statistics."""
        return mapping_cache_statistics(self.known_indirect_objects)

    def clear_cache(self):
        """Release resolved values while preserving compact lookup metadata."""
        self.known_indirect_objects.clear()
        self.release_object_stream_payloads(drop_stream=True)

    def release_object_stream_payloads(self, drop_stream=False):
        """Release any decoded object-stream payloads retained temporarily."""
        for source in self._object_streams.values():
            if source.release(drop_stream=drop_stream):
                self._object_stream_evicted += 1
        self._active_object_stream = None

    def _activate_object_stream(self, source):
        if source is self._active_object_stream:
            return
        if self._active_object_stream is not None:
            if self._active_object_stream.release():
                self._object_stream_evicted += 1
        self._active_object_stream = source

    def register_object_stream(self, objstm, key=None):
        if key is None:
            key = id(objstm)
        if key in self._object_streams:
            self._object_streams[key].attach(objstm)
            return

        payload = objstm.filtered
        parser = ObjStmParser(payload)
        if self.depth_limit is not None:
            parser._depth_limit = self.depth_limit
        n_objects = objstm.get("N")
        if not isinstance(n_objects, int) or isinstance(n_objects, bool):
            parser.on_parser_error("Invalid /N of an object stream")
        entries = parser.index(n_objects)
        source = _ObjectStreamSource(
            self,
            key,
            objstm,
            objstm["First"],
            payload,
            retain_stream=self.cache_size is None,
        )
        self._object_streams[key] = source

        for number, offset in entries:
            # Generation is always 0 for compressed objects. Preserve the
            # first registered source, matching indirect-object registration.
            self._compressed_objects.setdefault((number, 0), (source, offset))
        if source.release():
            self._object_stream_evicted += 1
