import logging
log = logging.getLogger(__name__)

from .parsers import ObjStmParser
from .types import Stream


class _ObjectStreamSource(object):

    def __init__(self, stream, first_offset, payload):
        self.stream = stream
        self.first_offset = first_offset
        self._payload = payload
        self._parser = ObjStmParser(payload)

    def object(self, number, offset):
        payload = self._payload
        if payload is None:
            payload = self.stream.filtered
            self._payload = payload
            self._parser = ObjStmParser(payload)
        return self._parser.object_at(number, self.first_offset, offset)

    def release(self):
        had_payload = self._payload is not None or 'filtered' in self.stream.__dict__
        self._payload = None
        self._parser = None
        self.stream.__dict__.pop('filtered', None)
        return had_payload


class Registry(object):

    """ Registry of known indirect objects  """

    def __init__(self):
        self.known_indirect_objects = {}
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

    def is_registered(self, n, gen):
        return (n, gen) in self.known_indirect_objects

    def register(self, obj, b_offset=None, e_offset=None, force=False):
        if force or not self.is_registered(obj.num, obj.gen):
            key = obj.num, obj.gen
            self.known_indirect_objects[key] = obj.val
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

    def release_object_stream_payloads(self):
        """Release any decoded object-stream payloads retained temporarily."""
        for source in self._object_streams.values():
            if source.release():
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
            return

        payload = objstm.filtered
        parser = ObjStmParser(payload)
        entries = parser.index(objstm["N"])
        source = _ObjectStreamSource(objstm, objstm["First"], payload)
        self._object_streams[key] = source

        for number, offset in entries:
            # Generation is always 0 for compressed objects. Preserve the
            # first registered source, matching indirect-object registration.
            self._compressed_objects.setdefault((number, 0), (source, offset))
        if source.release():
            self._object_stream_evicted += 1
